"""Ollama integration service for local LLM inference."""
import json
import logging
import re
import time
from typing import Any
import httpx
from ..config import settings

logger = logging.getLogger(__name__)


def is_available() -> bool:
    """Check if the local Ollama instance is reachable."""
    try:
        response = httpx.get(f"{settings.ollama_host}/api/tags", timeout=2.0)
        return bool(response.status_code == 200)
    except (httpx.RequestError, Exception):
        return False


def generate(prompt: str, system: str | None = None) -> str:
    """
    Execute generation on local Ollama instance with timeout and retry logic.
    Retries up to 2 times on transport/connection errors with exponential backoff.
    """
    url = f"{settings.ollama_host}/api/generate"
    payload: dict[str, Any] = {
        "model": settings.ollama_model,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.2},
    }
    if system:
        payload["system"] = system

    max_retries = 2
    delay = 1.0

    for attempt in range(max_retries + 1):
        try:
            response = httpx.post(url, json=payload, timeout=120.0)
            response.raise_for_status()
            data: dict[str, Any] = response.json()
            return str(data.get("response", "")).strip()
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.NetworkError) as exc:
            if attempt < max_retries:
                logger.warning(
                    "Ollama connection error (attempt %d/%d): %s. Retrying in %.1fs...",
                    attempt + 1,
                    max_retries,
                    exc,
                    delay,
                )
                time.sleep(delay)
                delay *= 2.0
            else:
                logger.error("Ollama connection failed after %d retries: %s", max_retries, exc)
                raise
        except httpx.HTTPStatusError as exc:
            logger.error("Ollama returned HTTP error status %s: %s", exc.response.status_code, exc)
            raise

    raise RuntimeError("Failed to generate response from Ollama")


def summarize_chunk(text: str) -> dict[str, Any]:
    """
    Generate structured academic notes from chunk text using strict JSON format.
    Falls back gracefully to raw summary if JSON parsing fails.
    """
    system_prompt = (
        "You are a careful academic editor. Extract high-yield study material from the SOURCE text. "
        "Your response must be ONLY a valid JSON object matching this schema:\n"
        "{\n"
        '  "summary": "Concise overview paragraph preserving key facts.",\n'
        '  "definitions": ["Term: definition"],\n'
        '  "formulas": ["Formula or equation"],\n'
        '  "terminology": ["Key concept or term"],\n'
        '  "examples": ["Illustrative example or application"],\n'
        '  "exam_tips": ["Crucial distinction, pitfall, or exam reminder"]\n'
        "}\n"
        "Do not invent information. If a category is absent, provide an empty list. Output strict JSON only."
    )

    prompt = f"SOURCE TEXT:\n{text}\n\nProduce structured JSON study notes:"

    try:
        raw_output = generate(prompt=prompt, system=system_prompt)
    except Exception as exc:
        logger.warning("Local Ollama inference failed during chunk summarization: %s", exc)
        return {
            "summary": text[:400] + ("..." if len(text) > 400 else ""),
            "definitions": [],
            "formulas": [],
            "terminology": [],
            "examples": [],
            "exam_tips": [],
        }

    # Extract JSON from response, handling potential markdown code fence wrappers
    cleaned_json = raw_output.strip()
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned_json, re.DOTALL)
    if match:
        cleaned_json = match.group(1).strip()
    elif "{" in cleaned_json and "}" in cleaned_json:
        start_idx = cleaned_json.find("{")
        end_idx = cleaned_json.rfind("}")
        cleaned_json = cleaned_json[start_idx : end_idx + 1]

    try:
        parsed: Any = json.loads(cleaned_json)
        if isinstance(parsed, dict):
            return {
                "summary": str(parsed.get("summary", "")).strip() or raw_output[:400],
                "definitions": list(parsed.get("definitions") or []),
                "formulas": list(parsed.get("formulas") or []),
                "terminology": list(parsed.get("terminology") or []),
                "examples": list(parsed.get("examples") or []),
                "exam_tips": list(parsed.get("exam_tips") or []),
            }
    except Exception as exc:
        logger.warning("Failed to parse JSON response from Ollama: %s. Using raw summary fallback.", exc)

    return {
        "summary": raw_output,
        "definitions": [],
        "formulas": [],
        "terminology": [],
        "examples": [],
        "exam_tips": [],
    }
