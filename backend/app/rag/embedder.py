"""Embedding backends.

- `NebiusEmbedder`: OpenAI-compatible /embeddings endpoint (real semantic vectors).
- `LocalLSAEmbedder`: offline fallback: TF-IDF (word + character n-grams) reduced with
  truncated SVD (latent semantic analysis). No downloads, deterministic. It captures
  co-occurrence semantics, not deep meaning, which is why retrieval is hybrid with BM25.
"""
from __future__ import annotations

from typing import Protocol

import httpx
import numpy as np


class Embedder(Protocol):
    name: str

    def fit(self, corpus: list[str]) -> None: ...
    async def embed(self, texts: list[str]) -> np.ndarray: ...


def _normalise(m: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (m / norms).astype("float32")


class LocalLSAEmbedder:
    def __init__(self, dims: int = 256, seed: int = 7) -> None:
        from sklearn.decomposition import TruncatedSVD
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.pipeline import FeatureUnion

        self.name = f"local-lsa-{dims}"
        self._vec = FeatureUnion([
            ("word", TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True, stop_words="english")),
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2, sublinear_tf=True)),
        ])
        self._svd = TruncatedSVD(n_components=dims, random_state=seed)
        self._fitted = False

    def fit(self, corpus: list[str]) -> None:
        x = self._vec.fit_transform(corpus)
        n = min(self._svd.n_components, x.shape[1] - 1, x.shape[0] - 1)
        self._svd.n_components = max(2, n)
        self._svd.fit(x)
        self._fitted = True

    async def embed(self, texts: list[str]) -> np.ndarray:
        if not self._fitted:
            raise RuntimeError("LocalLSAEmbedder must be fitted on the corpus first")
        return _normalise(self._svd.transform(self._vec.transform(texts)))


class NebiusEmbedder:
    def __init__(self, model: str, base_url: str, api_key: str, client: httpx.AsyncClient | None = None,
                 batch_size: int = 64, timeout_s: float = 60) -> None:
        self.name = model
        self.model = model
        self.url = base_url.rstrip("/") + "/embeddings"
        self.headers = {"Authorization": f"Bearer {api_key}"}
        self.client = client or httpx.AsyncClient()
        self.batch_size = batch_size
        self.timeout_s = timeout_s

    def fit(self, corpus: list[str]) -> None:  # pre-trained model: nothing to fit
        return None

    async def embed(self, texts: list[str]) -> np.ndarray:
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            batch = [t[:8000] for t in texts[i:i + self.batch_size]]
            r = await self.client.post(self.url, json={"model": self.model, "input": batch},
                                       headers=self.headers, timeout=self.timeout_s)
            r.raise_for_status()
            data = sorted(r.json()["data"], key=lambda d: d["index"])
            out.extend(d["embedding"] for d in data)
        return _normalise(np.asarray(out, dtype="float32"))
