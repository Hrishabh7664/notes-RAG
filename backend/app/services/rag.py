from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import Chunk
from .embeddings import embed, as_json, similarity
from .ollama import generate


def index_document(db: Session, document_id: int):
    rows = db.scalars(select(Chunk).where(Chunk.document_id == document_id)).all()
    for row in rows:
        if not row.embedding_json:
            row.embedding_json = as_json(embed(row.source_text))
    db.commit()


def retrieve(db: Session, question: str, document_id: int | None = None, limit: int = 5):
    query = select(Chunk)
    if document_id:
        query = query.where(Chunk.document_id == document_id)
    rows = db.scalars(query).all()
    vector = embed(question)
    scored = [(similarity(row.embedding_json, vector), row) for row in rows if row.embedding_json]
    return [row for _, row in sorted(scored, key=lambda item: item[0], reverse=True)[:limit]]


def answer(db: Session, question: str, document_id: int | None = None):
    sources = retrieve(db, question, document_id)
    context = "\n\n".join(f"[Pages {c.page_start}-{c.page_end}] {c.source_text}" for c in sources)
    response = generate(f"Answer the question using only CONTEXT. If it is not supported, say so. Include page references like [Pages 2-3].\n\nCONTEXT:\n{context}\n\nQUESTION: {question}", "You are a grounded study assistant. Never fabricate citations.")
    return {"answer": response, "sources": [{"pages": f"{c.page_start}-{c.page_end}", "section": c.section} for c in sources]}
