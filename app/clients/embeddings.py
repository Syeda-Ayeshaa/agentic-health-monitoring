"""Shared local Hugging Face sentence embedding client."""

import asyncio
import math
import threading
from pathlib import Path

from fastembed import TextEmbedding


class EmbeddingClient:
    """Small CPU-only ONNX model wrapper with lazy loading and async methods."""

    def __init__(self, model_name: str, dimensions: int, cache_dir: Path):
        self.model_name = model_name
        self.dimensions = dimensions
        self.cache_dir = cache_dir
        self._model: TextEmbedding | None = None
        self._lock = threading.Lock()

    def _get_model(self) -> TextEmbedding:
        if self._model is None:
            with self._lock:
                if self._model is None:
                    actual = TextEmbedding.get_embedding_size(self.model_name)
                    if actual != self.dimensions:
                        raise ValueError(
                            f"Configured embedding dimensions {self.dimensions} do not match "
                            f"{self.model_name} ({actual})."
                        )
                    self.cache_dir.mkdir(parents=True, exist_ok=True)
                    self._model = TextEmbedding(
                        model_name=self.model_name,
                        cache_dir=str(self.cache_dir.resolve()),
                        threads=2,
                        lazy_load=True,
                    )
        return self._model

    def _embed_one(self, text: str, query: bool) -> list[float]:
        model = self._get_model()
        iterator = model.query_embed([text]) if query else model.passage_embed([text])
        vector = next(iterator).tolist()
        if len(vector) != self.dimensions or not all(math.isfinite(value) for value in vector):
            raise ValueError("Embedding model returned an invalid vector.")
        return vector

    async def embed_document(self, text: str) -> list[float]:
        return await asyncio.to_thread(self._embed_one, text, False)

    async def embed_query(self, text: str) -> list[float]:
        return await asyncio.to_thread(self._embed_one, text, True)
