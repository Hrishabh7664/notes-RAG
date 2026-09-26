"""Local embedding generation service using Sentence Transformers."""
import json
import logging
from typing import Any, cast
import numpy as np
from ..config import settings

logger = logging.getLogger(__name__)

_model_instance: Any = None


def get_model() -> Any:
    """Lazy load SentenceTransformer model on first invocation."""
    global _model_instance
    if _model_instance is None:
        logger.info("Loading local embedding model: %s", settings.embedding_model)
        from sentence_transformers import SentenceTransformer
        _model_instance = SentenceTransformer(settings.embedding_model)
    return _model_instance


def is_available() -> bool:
    """Check if embedding dependencies are available without loading model immediately."""
    try:
        import sentence_transformers  # noqa: F401
        return True
    except ImportError:
        return False


def embed(texts: list[str], batch_size: int = 32) -> np.ndarray[Any, Any]:
    """
    Generate normalized 384-dimensional embeddings for a batch of texts.
    Returns a 2D numpy array of shape (len(texts), 384).
    """
    if not texts:
        return np.empty((0, 384), dtype=np.float32)

    model = get_model()
    embeddings = model.encode(
        texts,
        batch_size=batch_size,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    arr = np.asarray(embeddings, dtype=np.float32)
    return cast(np.ndarray[Any, Any], arr)


def embed_one(text: str) -> list[float]:
    """Generate normalized embedding for a single text string."""
    arr = embed([text])
    return cast(list[float], arr[0].tolist())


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
