"""Local sentence-transformers embedding adapter."""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("app.embeddings")


class SentenceTransformerEmbeddingProvider:
    """Runs local text embeddings via sentence-transformers (Apache-2.0 model)."""

    license_name = "Apache-2.0"

    def __init__(
        self,
        model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
        device: str = "cpu",
    ) -> None:
        self.model_name = model_name
        self.device = device
        self._model: Any | None = None

    def _get_model(self) -> Any:
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            logger.info("loading_embedding_model model=%s device=%s", self.model_name, self.device)
            self._model = SentenceTransformer(self.model_name, device=self.device)
        return self._model

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        import numpy as np

        model = self._get_model()
        vectors = model.encode(
            texts,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        arr = np.asarray(vectors, dtype=np.float32)
        return arr.tolist()
