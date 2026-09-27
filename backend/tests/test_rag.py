"""Unit tests for vector retrieval and grounded RAG synthesis."""
import json
import pytest
from unittest.mock import patch
import numpy as np

from app.models import Chunk
from app.services.rag import (
    retrieve,
    answer,
    extract_citations,
    NOT_COVERED_FALLBACK,
)
from app.services.embeddings import similarity


def test_cosine_similarity_ranking():
    """Verify that retrieve() ranks chunks accurately using vector dot product."""
    # Synthetic 3-dimensional normalized vectors for testing
    # Query vector pointing along x-axis
    query_vec = [1.0, 0.0, 0.0]

    # Chunk 1: nearly parallel to query
    c1_vec = [0.99, 0.1, 0.0]
    c1_vec = (np.array(c1_vec) / np.linalg.norm(c1_vec)).tolist()

    # Chunk 2: orthogonal
    c2_vec = [0.0, 1.0, 0.0]

    # Chunk 3: negative correlation
    c3_vec = [-0.8, 0.6, 0.0]

    c1 = Chunk(id="c1", document_id="doc1", chunk_index=0, page_start=1, page_end=1, section="Intro", source_text="High relevance text", embedding_json=json.dumps(c1_vec))
    c2 = Chunk(id="c2", document_id="doc1", chunk_index=1, page_start=2, page_end=2, section="Body", source_text="Medium relevance text", embedding_json=json.dumps(c2_vec))
    c3 = Chunk(id="c3", document_id="doc1", chunk_index=2, page_start=3, page_end=3, section="Extra", source_text="Low relevance text", embedding_json=json.dumps(c3_vec))

    with patch("app.services.rag.embed_one", return_value=query_vec):
        ranked = retrieve(query="test query", chunks=[c2, c3, c1], top_k=3)

    assert len(ranked) == 3
    assert ranked[0][0].id == "c1"
    assert ranked[1][0].id == "c2"
    assert ranked[2][0].id == "c3"
    assert ranked[0][1] > ranked[1][1] > ranked[2][1]


def test_citation_extraction():
    """Verify regex extraction of [Pages X-Y] and [Page X] citations."""
    sample_text = (
        "According to [Pages 12-14], photosynthesis occurs in chloroplasts. "
        "Also see [Page 7] for the ATP cycle diagram."
    )
    citations = extract_citations(sample_text)
    assert len(citations) == 2
    assert "[Pages 12-14]" in citations
    assert "[Page 7]" in citations


def test_rag_fallback_when_no_context():
    """Verify that answer() returns exact fallback when no chunks are retrieved."""
    result = answer(query="What is dark matter?", retrieved=[])
    assert result == NOT_COVERED_FALLBACK


def test_grounding_prompt_construction():
    """Verify that grounding prompt passes exact context and instructions to LLM."""
    chunk = Chunk(
        id="c1",
        document_id="doc1",
        chunk_index=0,
        page_start=5,
        page_end=6,
        section="Mitochondria",
        source_text="Mitochondria generate ATP through oxidative phosphorylation.",
    )

    with patch("app.services.rag.generate") as mock_generate:
        mock_generate.return_value = "Mitochondria produce ATP [Pages 5-6]."
        ans = answer(query="What does mitochondria do?", retrieved=[(chunk, 0.95)])

        assert ans == "Mitochondria produce ATP [Pages 5-6]."
        mock_generate.assert_called_once()
        prompt_arg = mock_generate.call_args.kwargs["prompt"]
        system_arg = mock_generate.call_args.kwargs["system"]

        assert "Mitochondria generate ATP" in prompt_arg
        assert "[Pages 5-6]" in prompt_arg
        assert "What does mitochondria do?" in prompt_arg
        assert NOT_COVERED_FALLBACK in system_arg
