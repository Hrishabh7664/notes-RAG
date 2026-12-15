"""Local embedding generation service backed by Ollama's embedding API."""
import json
import logging
from typing import Any, cast
import httpx
import numpy as np
from ..config import settings

logger = logging.getLogger(__name__)

def _embed_batch(texts: list[str]) -> np.ndarray[Any, Any]:
    """Request vectors from the configured local Ollama embedding model."""
    response = httpx.post(
        f"{settings.ollama_host.rstrip('/')}/api/embed",
        json={"model": settings.embedding_model, "input": texts},
        timeout=120.0,
    )
    response.raise_for_status()
    payload = response.json()
    vectors = payload.get("embeddings")
    if not isinstance(vectors, list) or len(vectors) != len(texts):
        raise RuntimeError("Ollama returned an unexpected embedding response.")
    array = np.asarray(vectors, dtype=np.float32)
    if array.ndim != 2 or array.shape[0] != len(texts):
        raise RuntimeError("Ollama returned embeddings with an invalid shape.")
    norms = np.linalg.norm(array, axis=1, keepdims=True)
    if np.any(norms == 0):
        raise RuntimeError("Ollama returned an empty embedding vector.")
    return np.asarray(array / norms, dtype=np.float32)


def is_available() -> bool:
    """Check that the Ollama embedding model is installed and can return a vector."""
    try:
        tags_response = httpx.get(f"{settings.ollama_host.rstrip('/')}/api/tags", timeout=3.0)
        tags_response.raise_for_status()
        models = tags_response.json().get("models", [])
        configured_name = settings.embedding_model.split(":", maxsplit=1)[0].lower()
        installed = any(
            str(model.get("name", model.get("model", ""))).split(":", maxsplit=1)[0].lower() == configured_name
            for model in models
        )
        if not installed:
            return False
        return len(_embed_batch(["embedding readiness check"])[0]) > 0
    except (httpx.HTTPError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        logger.warning("Local Ollama embedding model is unavailable: %s", exc)
        return False


def embed(texts: list[str], batch_size: int = 32) -> np.ndarray[Any, Any]:
    """
    Generate normalized embeddings through Ollama's local API.
    Returns one vector for each input text.
    """
    if not texts:
        return np.empty((0, 384), dtype=np.float32)

    if batch_size < 1:
        raise ValueError("batch_size must be a positive integer")
    batches = [_embed_batch(texts[index : index + batch_size]) for index in range(0, len(texts), batch_size)]
    return np.concatenate(batches, axis=0)


def embed_one(text: str) -> list[float]:
    """Generate normalized embedding for a single text string."""
    arr = embed([text])
    return arr[0].tolist()


def vector_to_json(vector: list[float] | np.ndarray[Any, Any]) -> str:
    """Serialize vector to JSON string."""
    if isinstance(vector, np.ndarray):
        return json.dumps(vector.tolist())
    return json.dumps(vector)


def json_to_vector(json_str: str) -> np.ndarray[Any, Any]:
    """Deserialize JSON string into a 1D numpy float array."""
    arr = np.asarray(json.loads(json_str), dtype=np.float32)
    return cast(np.ndarray[Any, Any], arr)


def similarity(vec_a: str | list[float] | np.ndarray[Any, Any], vec_b: list[float] | np.ndarray[Any, Any]) -> float:
    """
    Compute cosine similarity between two normalized vectors.
    Since vectors are normalized, cosine similarity is equivalent to dot product.
    """
    a: np.ndarray[Any, Any] = json_to_vector(vec_a) if isinstance(vec_a, str) else np.asarray(vec_a, dtype=np.float32)
    b: np.ndarray[Any, Any] = json_to_vector(vec_b) if isinstance(vec_b, str) else np.asarray(vec_b, dtype=np.float32)
    return float(np.dot(a, b))
