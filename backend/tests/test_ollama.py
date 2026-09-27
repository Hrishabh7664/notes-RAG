"""Unit tests for Ollama local LLM integration and error handling."""
import json
from unittest.mock import patch, MagicMock
import httpx
import pytest

from app.services.ollama import is_available, generate, summarize_chunk


def test_is_available_true():
    """Verify is_available() returns True when Ollama /api/tags returns 200."""
    with patch("httpx.get") as mock_get:
        mock_get.return_value = MagicMock(status_code=200)
        assert is_available() is True


def test_is_available_false_on_connection_error():
    """Verify is_available() returns False on network error without throwing."""
    with patch("httpx.get") as mock_get:
        mock_get.side_effect = httpx.ConnectError("Connection refused")
        assert is_available() is False


def test_generate_retry_on_network_error():
    """Verify generate() retries on connection error before succeeding."""
    with patch("httpx.post") as mock_post, patch("time.sleep") as mock_sleep:
        # First call fails with ConnectError, second succeeds
        success_resp = MagicMock(status_code=200)
        success_resp.json.return_value = {"response": "Local response"}
        mock_post.side_effect = [httpx.ConnectError("Network glitch"), success_resp]

        result = generate("Test prompt")
        assert result == "Local response"
        assert mock_post.call_count == 2
        mock_sleep.assert_called_once()


def test_generate_fails_fast_on_4xx():
    """Verify generate() does not retry on 4xx client errors."""
    with patch("httpx.post") as mock_post:
        resp = MagicMock(status_code=404)
        resp.raise_for_status.side_effect = httpx.HTTPStatusError("Not found", request=MagicMock(), response=resp)
        mock_post.return_value = resp

        with pytest.raises(httpx.HTTPStatusError):
            generate("Test prompt")

        assert mock_post.call_count == 1


def test_summarize_chunk_parses_strict_json():
    """Verify summarize_chunk parses clean JSON structure from LLM."""
    mock_json_payload = json.dumps({
        "summary": "Photosynthesis is the process by which green plants make food.",
        "definitions": ["Chlorophyll: Green pigment"],
        "formulas": ["6CO2 + 6H2O -> C6H12O6 + 6O2"],
        "terminology": ["Thylakoid", "Stroma"],
        "examples": ["Oak trees converting solar energy"],
        "exam_tips": ["Remember light-dependent reactions occur in thylakoid membranes."],
    })

    with patch("app.services.ollama.generate", return_value=mock_json_payload):
        result = summarize_chunk("Sample source text about photosynthesis.")

    assert result["summary"] == "Photosynthesis is the process by which green plants make food."
    assert len(result["definitions"]) == 1
    assert len(result["formulas"]) == 1
    assert len(result["exam_tips"]) == 1


def test_summarize_chunk_handles_markdown_code_block():
    """Verify summarize_chunk parses JSON enclosed in markdown ```json code fence."""
    raw_markdown = (
        "Here are the study notes:\n```json\n"
        '{\n  "summary": "Newtonian mechanics governs motion.",\n  "definitions": ["Force: mass * accel"],\n  "formulas": ["F = ma"],\n  "terminology": ["Inertia"],\n  "examples": ["Falling apple"],\n  "exam_tips": ["Always check units!"]\n}\n'
        "```"
    )

    with patch("app.services.ollama.generate", return_value=raw_markdown):
        result = summarize_chunk("Newton laws source text.")

    assert "Newtonian mechanics" in result["summary"]
    assert result["formulas"] == ["F = ma"]


def test_summarize_chunk_fallback_on_invalid_json():
    """Verify graceful fallback to raw text summary when LLM output is not valid JSON."""
    raw_text = "This is a plain text summary without any JSON formatting."

    with patch("app.services.ollama.generate", return_value=raw_text):
        result = summarize_chunk("Some source text.")

    assert result["summary"] == raw_text
    assert result["definitions"] == []
    assert result["formulas"] == []
    assert result["exam_tips"] == []
