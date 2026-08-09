from app.services.pdf_ingest import _section


def test_section_uses_heading_like_first_line():
    assert _section("Photosynthesis\nPlants convert light into energy") == "Photosynthesis"


def test_section_falls_back_for_long_line():
    assert _section("x" * 300) == "General"
