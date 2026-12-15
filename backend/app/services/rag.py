"""Retrieval-Augmented Generation (RAG) query and grounding service."""
import logging
import math
import re
from typing import Any
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..config import settings
from ..models import Chunk
from .embeddings import embed_one, embed, vector_to_json, similarity
from .ollama import generate

logger = logging.getLogger(__name__)

NOT_COVERED_FALLBACK = "The provided material does not cover this."
_STOP_WORDS = {
    "about", "after", "again", "also", "and", "any", "are", "because", "been", "before", "being",
    "between", "but", "can", "could", "did", "does", "for", "from", "have", "how", "into", "its",
    "just", "more", "most", "not", "our", "out", "over", "same", "some", "such", "than", "that",
    "the", "their", "them", "then", "there", "these", "they", "this", "those", "through", "under",
    "what", "when", "where", "which", "while", "with", "would", "your",
}


def _lexical_retrieve(query: str, chunks: list[Chunk], top_k: int) -> list[tuple[Chunk, float]]:
    """Provide local keyword search when vector embeddings are unavailable."""
    def tokenize(text: str) -> list[str]:
        return [term for term in re.findall(r"[a-z0-9]{2,}", text.lower()) if term not in _STOP_WORDS]

    query_terms = set(tokenize(query))
    if not query_terms or not chunks:
        return []
    tokenized = [(chunk, tokenize(chunk.source_text)) for chunk in chunks]
    document_frequency = {
        term: sum(1 for _, terms in tokenized if term in set(terms))
        for term in query_terms
    }
    scored: list[tuple[Chunk, float]] = []
    total = len(tokenized)
    for chunk, terms in tokenized:
        term_counts = {term: terms.count(term) for term in query_terms if term in terms}
        if not term_counts:
            continue
        score = sum(
            (count / (count + 1.2)) * math.log(1 + total / (1 + document_frequency[term]))
            for term, count in term_counts.items()
        )
        scored.append((chunk, score))
    scored.sort(key=lambda item: item[1], reverse=True)
    return scored[:top_k]


def index_document(db: Session, document_id: str) -> None:
    """Generate and persist vector embeddings for unindexed chunks of a document."""
    chunks = db.scalars(
        select(Chunk)
        .where(Chunk.document_id == document_id)
        .order_by(Chunk.chunk_index)
    ).all()

    unindexed = [c for c in chunks if not c.embedding_json]
    if not unindexed:
        return

    logger.info("Indexing %d chunks for document %s", len(unindexed), document_id)
    texts = [c.source_text for c in unindexed]
    embeddings = embed(texts, batch_size=32)

    for chunk, vec in zip(unindexed, embeddings):
        chunk.embedding_json = vector_to_json(vec)

    db.commit()


def retrieve(
    query: str,
    chunks: list[Chunk],
    top_k: int = settings.rag_top_k,
) -> list[tuple[Chunk, float]]:
    """
    Rank chunks by cosine similarity to the query embedding.
    Returns list of (Chunk, similarity_score) sorted descending.
    """
    indexed = [c for c in chunks if c.embedding_json]
    if not indexed:
        return _lexical_retrieve(query, chunks, top_k)

    try:
        query_vec = embed_one(query)
    except Exception as exc:
        logger.warning("Query embedding generation failed: %s", exc)
        return _lexical_retrieve(query, chunks, top_k)
    scored: list[tuple[Chunk, float]] = []

    for chunk in indexed:
        if chunk.embedding_json:
            score = similarity(chunk.embedding_json, query_vec)
            scored.append((chunk, score))

    scored.sort(key=lambda item: item[1], reverse=True)
    return scored[:top_k]


def retrieve_from_db(
    db: Session,
    query: str,
    document_id: str | None = None,
    top_k: int = settings.rag_top_k,
) -> list[tuple[Chunk, float]]:
    """Retrieve top-K matching chunks from the database across document or entire library."""
    stmt = select(Chunk)
    if document_id:
        stmt = stmt.where(Chunk.document_id == document_id)

    chunks = list(db.scalars(stmt).all())
    return retrieve(query=query, chunks=chunks, top_k=top_k)


def extract_citations(text: str) -> list[str]:
    """Extract page citations matching '[Pages X-Y]' or '[Page X]'."""
    pattern = re.compile(r"\[Pages?\s+(\d+(?:[–-]\d+)?)\]", re.IGNORECASE)
    return [match.group(0) for match in pattern.finditer(text)]


def answer(
    query: str,
    retrieved: list[tuple[Chunk, float]],
    history: list[dict[str, str]] | None = None,
) -> str:
    """
    Synthesize a strictly grounded answer from retrieved chunks using local LLM.
    Strictly instructs model to say 'The provided material does not cover this.'
    if context does not support the answer.
    """
    if not retrieved:
        return NOT_COVERED_FALLBACK

    context_blocks: list[str] = []
    for chunk, _ in retrieved:
        pages_ref = (
            f"Pages {chunk.page_start}"
            if chunk.page_start == chunk.page_end
            else f"Pages {chunk.page_start}-{chunk.page_end}"
        )
        context_blocks.append(f"[{pages_ref}] (Section: {chunk.section})\n{chunk.source_text}")

    context = "\n\n".join(context_blocks)

    recent_history = (history or [])[-6:]
    conversation = "\n".join(
        f"{turn['role'].upper()}: {turn['content'][:1200]}"
        for turn in recent_history
        if turn.get("role") in {"user", "assistant"} and turn.get("content", "").strip()
    )
    system_prompt = (
        "You are a rigorous, academic study assistant. "
        "Answer the latest question using ONLY the provided CONTEXT. The conversation history may be used "
        "only to understand follow-up references; it is not a source of facts. "
        f"If the answer is not supported by the context, respond exactly: '{NOT_COVERED_FALLBACK}' "
        "Never fabricate citations. Always cite page ranges like [Pages 2-3]."
    )

    prompt = (
        f"CONTEXT:\n{context}\n\n"
        f"RECENT CONVERSATION (for follow-up references only):\n{conversation or '(new conversation)'}\n\n"
        f"QUESTION: {query}\n\n"
        "GROUNDED ANSWER:"
    )

    try:
        response_text = generate(prompt=prompt, system=system_prompt)
        return response_text.strip()
    except Exception as exc:
        logger.warning("Ollama inference error during RAG answer: %s", exc)
        return f"[Local LLM Unavailable] Context excerpts:\n" + "\n---\n".join(
            f"[{c.page_start}-{c.page_end}]: {c.source_text[:200]}..." for c, _ in retrieved[:2]
        )


def answer_question(
    db: Session,
    question: str,
    document_id: str | None = None,
    history: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """End-to-end question answering pipeline returning grounded answer and sources."""
    prior_user_questions = [
        turn["content"] for turn in (history or [])[-4:]
        if turn.get("role") == "user" and turn.get("content", "").strip()
    ]
    retrieval_query = " ".join(prior_user_questions[-1:] + [question])
    retrieved = retrieve_from_db(db, query=retrieval_query, document_id=document_id, top_k=settings.rag_top_k)
    response_text = answer(query=question, retrieved=retrieved, history=history)
    citations = extract_citations(response_text)

    sources = [
        {
            "chunk_id": chunk.id,
            "document_id": chunk.document_id,
            "section": chunk.section,
            "pages": f"{chunk.page_start}-{chunk.page_end}",
            "page_start": chunk.page_start,
            "page_end": chunk.page_end,
            "score": round(score, 4),
        }
        for chunk, score in retrieved
    ]

    return {
        "answer": response_text,
        "sources": sources,
        "citations": citations,
        "grounded": response_text != NOT_COVERED_FALLBACK and bool(retrieved),
    }
