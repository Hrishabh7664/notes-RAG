"""Ollama integration service for local LLM inference."""
import json
import logging
import re
import time
import base64
from typing import Any
import httpx
from ..config import settings

logger = logging.getLogger(__name__)
_VISION_MODEL_CACHE: dict[str, bool] = {}
_WORD_PATTERN = re.compile(r"\b[\w]+(?:['’][\w]+)*\b", re.UNICODE)


def word_count(text: str) -> int:
    """Count words consistently for summary compression targets."""
    return len(_WORD_PATTERN.findall(text))


def limit_words(text: str, maximum: int) -> str:
    """Keep a response within a hard word limit and end it at a clean boundary."""
    if maximum <= 0:
        return ""
    spans = list(_WORD_PATTERN.finditer(text))
    if len(spans) <= maximum:
        return text.strip()
    cutoff = spans[max(1, maximum) - 1].end()
    prefix = text[:cutoff]
    boundary = max(prefix.rfind("\n"), prefix.rfind(". "), prefix.rfind("? "), prefix.rfind("! "))
    if boundary >= cutoff * 0.82:
        cutoff = boundary + (1 if prefix[boundary] == "\n" else 1)
    return text[:cutoff].rstrip(" \t\r\n.,;:-") + "…"


def generate_with_word_limit(
    source: str,
    maximum_words: int,
    instructions: str,
    system: str,
) -> str:
    """Summarize source text to a word budget, then enforce the budget locally."""
    budget = max(1, maximum_words)
    raw = generate(
        prompt=(
            f"{instructions}\n\nThe complete response must contain no more than {budget} words. "
            f"Preserve the most useful information and do not add facts.\n\nSOURCE:\n{source}"
        ),
        system=system,
    ).strip()
    if word_count(raw) > budget:
        try:
            raw = generate(
                prompt=(
                    f"Rewrite the following content in no more than {budget} words. Preserve its key facts and "
                    f"any citations or timestamps. Return only the shortened content.\n\nCONTENT:\n{raw}"
                ),
                system=system,
            ).strip()
        except Exception as exc:
            logger.warning("Could not run the summary length pass; enforcing the limit locally: %s", exc)
    return limit_words(raw, budget)


def is_available() -> bool:
    """Check if the local Ollama instance is reachable."""
    try:
        response = httpx.get(f"{settings.ollama_host}/api/tags", timeout=2.0)
        return bool(response.status_code == 200)
    except (httpx.RequestError, Exception):
        return False


def list_available_models() -> list[dict[str, Any]]:
    """List installed Ollama models that can generate text, excluding embedding-only models."""
    base_url = settings.ollama_host.rstrip("/")
    tags_response = httpx.get(f"{base_url}/api/tags", timeout=5.0)
    tags_response.raise_for_status()
    tags = tags_response.json().get("models", [])
    available: list[dict[str, Any]] = []
    for tag in tags:
        name = str(tag.get("name", tag.get("model", ""))).strip()
        if not name:
            continue
        try:
            show_response = httpx.post(
                f"{base_url}/api/show",
                json={"model": name},
                timeout=5.0,
            )
            show_response.raise_for_status()
            show = show_response.json()
            capabilities = show.get("capabilities")
            if isinstance(capabilities, list):
                can_generate = any(capability in {"completion", "chat"} for capability in capabilities)
            else:
                details = show.get("details", {})
                can_generate = str(details.get("family", "")).lower() != "bert"
            if can_generate:
                available.append({
                    "name": name,
                    "size": tag.get("size"),
                    "vision": isinstance(capabilities, list) and "vision" in capabilities,
                })
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            logger.warning("Could not inspect local Ollama model %s: %s", name, exc)
    return available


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


def describe_pdf_figure(image_bytes: bytes) -> str | None:
    """Describe a PDF figure with the selected local model when it supports vision."""
    base_url = settings.ollama_host.rstrip("/")
    try:
        model_name = settings.ollama_model
        supports_vision = _VISION_MODEL_CACHE.get(model_name)
        if supports_vision is None:
            show = httpx.post(
                f"{base_url}/api/show", json={"model": model_name}, timeout=8.0
            )
            show.raise_for_status()
            capabilities = show.json().get("capabilities", [])
            supports_vision = isinstance(capabilities, list) and "vision" in capabilities
            _VISION_MODEL_CACHE[model_name] = supports_vision
        if not supports_vision:
            return None
        response = httpx.post(
            f"{base_url}/api/generate",
            json={
                "model": model_name,
                "prompt": (
                    "Describe this educational PDF figure for study notes. Identify its topic, labels, "
                    "relationships, steps, and any visible values. Be concise, factual, and do not guess. "
                    "If it is decorative or unreadable, say so briefly."
                ),
                "images": [base64.b64encode(image_bytes).decode("ascii")],
                "stream": False,
                "options": {"temperature": 0.1},
            },
            timeout=120.0,
        )
        response.raise_for_status()
        description = str(response.json().get("response", "")).strip()
        return description[:1200] or None
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        logger.info("PDF figure vision analysis unavailable: %s", exc)
        return None


def _parse_study_notes(raw_output: str) -> dict[str, Any] | None:
    """Parse the structured note response, including optional Markdown fences."""
    cleaned = raw_output.strip()
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if match:
        cleaned = match.group(1).strip()
    elif "{" in cleaned and "}" in cleaned:
        cleaned = cleaned[cleaned.find("{") : cleaned.rfind("}") + 1]
    try:
        parsed: Any = json.loads(cleaned)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(parsed, dict):
        return None

    def string_list(value: Any) -> list[str]:
        values = value if isinstance(value, list) else [value] if isinstance(value, str) else []
        return [str(item).strip() for item in values if str(item).strip()]

    return {
        "summary": str(parsed.get("summary", "")).strip() or raw_output,
        "definitions": string_list(parsed.get("definitions")),
        "formulas": string_list(parsed.get("formulas")),
        "terminology": string_list(parsed.get("terminology")),
        "examples": string_list(parsed.get("examples")),
        "exam_tips": string_list(parsed.get("exam_tips")),
    }


def _notes_word_count(notes: dict[str, Any]) -> int:
    return sum(
        word_count(item) if isinstance(item, str) else sum(word_count(str(value)) for value in item)
        for item in notes.values()
        if isinstance(item, (str, list))
    )


def _fit_study_notes(notes: dict[str, Any], maximum: int) -> dict[str, Any]:
    """Trim note fields in priority order while keeping the structured schema valid."""
    remaining = max(1, maximum)
    fitted: dict[str, Any] = {}
    for key in ("summary", "definitions", "formulas", "terminology", "examples", "exam_tips"):
        value = notes.get(key, "" if key == "summary" else [])
        if isinstance(value, str):
            kept = "" if remaining <= 0 else (
                limit_words(value, remaining) if word_count(value) > remaining else value.strip()
            )
            fitted[key] = kept
            remaining -= word_count(kept)
        else:
            kept_values: list[str] = []
            for entry in value if isinstance(value, list) else []:
                if remaining <= 0:
                    break
                item = str(entry).strip()
                kept = limit_words(item, remaining) if word_count(item) > remaining else item
                if kept:
                    kept_values.append(kept)
                    remaining -= word_count(kept)
            fitted[key] = kept_values
    return fitted


def summarize_chunk(text: str) -> dict[str, Any]:
    """Generate structured study notes capped at one quarter of the source words."""
    budget = max(1, word_count(text) // 4)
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
        f"The combined word count across every field must not exceed {budget} words. "
        "Do not invent information. If a category is absent, provide an empty list. Output strict JSON only."
    )

    prompt = f"SOURCE TEXT:\n{text}\n\nProduce concise structured JSON study notes:"
    try:
        raw_output = generate(prompt=prompt, system=system_prompt)
    except Exception as exc:
        logger.warning("Local Ollama inference failed during chunk summarization: %s", exc)
        fallback = {
            "summary": text,
            "definitions": [],
            "formulas": [],
            "terminology": [],
            "examples": [],
            "exam_tips": [],
        }
        return _fit_study_notes(fallback, budget)

    notes = _parse_study_notes(raw_output) or {
        "summary": raw_output,
        "definitions": [],
        "formulas": [],
        "terminology": [],
        "examples": [],
        "exam_tips": [],
    }
    if _notes_word_count(notes) > budget:
        try:
            shorter = generate(
                prompt=(
                    f"Condense the source into this exact JSON study-note schema: {json.dumps(notes)}\n"
                    f"Use no more than {budget} words across all fields. Keep only the highest-value facts. "
                    f"Do not add information beyond this SOURCE:\n{text}"
                ),
                system=system_prompt,
            )
            notes = _parse_study_notes(shorter) or notes
        except Exception as exc:
            logger.warning("Could not run the note compression pass; enforcing the word cap locally: %s", exc)
    return _fit_study_notes(notes, budget)
