import httpx
from ..config import settings


def generate(prompt: str, system: str = "") -> str:
    payload = {"model": settings.ollama_model, "prompt": prompt, "system": system, "stream": False, "options": {"temperature": 0.2}}
    try:
        response = httpx.post(f"{settings.ollama_base_url}/api/generate", json=payload, timeout=300)
        response.raise_for_status()
        return response.json().get("response", "").strip()
    except Exception:
        # Keeps ingestion useful when Ollama is not running: source-grounded excerpts
        # are still rendered and can be regenerated later.
        return "[Local model unavailable] " + prompt[:700].replace("\n", " ")


def summarize(text: str, level: str = "detailed") -> str:
    return generate(
        f"Create {level} study notes from the source below. Preserve definitions, formulas, examples, terminology, relationships, and exam-relevant facts. Do not invent information. Use concise Markdown with a short overview, key terms, bullets, and an Important/Remember callout when justified.\n\nSOURCE:\n{text}",
        "You are a careful academic editor. Your answer must be grounded only in SOURCE.",
    )
