import json
from functools import lru_cache
import numpy as np
from ..config import settings


@lru_cache(maxsize=1)
def model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(settings.embedding_model)


def embed(text: str) -> list[float]:
    return model().encode(text, normalize_embeddings=True).tolist()


def as_json(vector: list[float]) -> str:
    return json.dumps(vector)


def similarity(a: str, b: list[float]) -> float:
    return float(np.dot(np.array(json.loads(a)), np.array(b)))
