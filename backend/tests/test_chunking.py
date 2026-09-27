"""Unit tests for PDF ingestion and chunking logic."""
import pytest
from app.services.pdf_ingest import _extract_section, _section, chunk_pages, Page


def test_section_extraction_heuristics():
    """Verify heuristic section extraction across various heading formats."""
    assert _extract_section("Photosynthesis\nPlants convert light into chemical energy.") == "Photosynthesis"
    assert _extract_section("1.1 Background\nThis section introduces the domain.") == "1.1 Background"
    assert _extract_section("Chapter 4: Linear Algebra\nVector spaces and matrices.") == "Chapter 4: Linear Algebra"
    assert _extract_section("Section 2 - Methods\nExperimental setup and protocol.") == "Section 2 - Methods"
    assert _section("Photosynthesis\nPlants convert light into energy") == "Photosynthesis"


def test_section_fallback_for_long_or_lowercase_line():
    """Verify fallback to 'Untitled Section' when line is too long or does not resemble a heading."""
    assert _extract_section("x" * 300) == "Untitled Section"
    assert _extract_section("this is a regular lowercase sentence that is not a heading.\nSecond line.") == "Untitled Section"
    assert _extract_section("") == "Untitled Section"


def test_chunk_pages_preserves_page_boundaries():
    """Verify that every chunk maintains valid page_start and page_end."""
    pages = [
        Page(number=1, text="Page 1 content. " * 30),
        Page(number=2, text="Page 2 content. " * 30),
        Page(number=3, text="Page 3 content. " * 30),
    ]

    chunks = chunk_pages(pages, chunk_size=500, chunk_overlap=100)

    assert len(chunks) > 0
    for chunk in chunks:
        assert chunk.page_start >= 1
        assert chunk.page_end <= 3
        assert chunk.page_start <= chunk.page_end
        assert len(chunk.source_text) > 0


def test_chunk_pages_never_merge_non_adjacent_pages():
    """Verify that non-adjacent pages are never combined into a single chunk."""
    pages = [
        Page(number=1, text="Short text on page 1."),
        Page(number=5, text="Short text on page 5 after gap."),
    ]

    chunks = chunk_pages(pages, chunk_size=1000, chunk_overlap=100)

    # Must produce separate chunks because pages 1 and 5 are non-adjacent
    assert len(chunks) == 2
    assert chunks[0].page_start == 1
    assert chunks[0].page_end == 1
    assert "page 1" in chunks[0].source_text

    assert chunks[1].page_start == 5
    assert chunks[1].page_end == 5
    assert "page 5" in chunks[1].source_text


def test_chunk_overlap_correctness():
    """Verify that consecutive chunks from the same page span carry forward overlap."""
    long_text = "Word" + " and another token" * 150
    pages = [Page(number=1, text=long_text)]

    chunk_size = 300
    chunk_overlap = 60
    chunks = chunk_pages(pages, chunk_size=chunk_size, chunk_overlap=chunk_overlap)

    assert len(chunks) >= 2
    # Verify that the end of chunk 0 appears in chunk 1
    end_of_first = chunks[0].source_text[-40:]
    assert end_of_first in chunks[1].source_text
