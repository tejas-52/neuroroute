"""Hybrid retriever: dense vectors (FAISS inner product) + BM25, with exact-ID boosting.

Final score = 0.6 * dense cosine + 0.4 * BM25 (normalised by the best hit) + 0.6 if the
query names the document id. Scores are clipped to [0, 1] and reported per hit.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from pathlib import Path

import numpy as np

from app.core.data_services import RetrievedChunk
from app.rag.bm25 import BM25
from app.rag.embedder import Embedder
from app.rag.loaders import Document

_ID_RE = re.compile(r"\b(DOC|PRD|PROJ|TCK|CUST|EMP|HR|SUP)-\d+\b", re.I)

try:  # FAISS is optional; numpy dot product gives identical results for a corpus this small
    import faiss  # type: ignore
except ImportError:  # pragma: no cover
    faiss = None


class HybridIndex:
    def __init__(self, embedder: Embedder, cache_dir: Path | None = None) -> None:
        self.embedder = embedder
        self.cache_dir = cache_dir
        self.docs: list[Document] = []
        self.vectors: np.ndarray | None = None
        self.bm25: BM25 | None = None
        self._faiss = None

    async def build(self, docs: list[Document]) -> None:
        if not docs:
            raise ValueError("cannot build an index without documents")
        self.docs = docs
        texts = [f"{d.title}\n{d.text}" for d in docs]
        self.embedder.fit(texts)
        self.vectors = await self._cached_embed(texts)
        self.bm25 = BM25(texts)
        if faiss is not None:
            self._faiss = faiss.IndexFlatIP(self.vectors.shape[1])
            self._faiss.add(self.vectors)

    async def _cached_embed(self, texts: list[str]) -> np.ndarray:
        key = hashlib.sha256(("\x1f".join(texts) + self.embedder.name).encode()).hexdigest()[:16]
        path = self.cache_dir / f"emb-{re.sub(r'[^a-zA-Z0-9]+', '_', self.embedder.name)}-{key}.npy" if self.cache_dir else None
        if path and path.exists() and not self.embedder.name.startswith("local-"):
            return np.load(path)
        vecs = await self.embedder.embed(texts)
        if path and not self.embedder.name.startswith("local-"):
            path.parent.mkdir(parents=True, exist_ok=True)
            np.save(path, vecs)
        return vecs

    async def search(self, query: str, top_k: int = 5, prefer: str | None = None,
                     collections: set[str] | None = None, allowed: Callable[[Document], bool] | None = None,
                     withheld: list[Document] | None = None) -> list[RetrievedChunk]:
        """allowed: access filter applied before ranking (documents it rejects are never returned).
        withheld: if given, receives the rejected documents that would have ranked in the top_k,
        so the caller can say that something relevant exists but is restricted."""
        if self.vectors is None or self.bm25 is None:
            raise RuntimeError("index not built")
        qv = await self.embedder.embed([query])
        if self._faiss is not None:
            k = min(len(self.docs), max(50, top_k * 10))
            sims, idx = self._faiss.search(qv, k)
            dense = dict(zip(idx[0].tolist(), sims[0].tolist()))
        else:
            sims = (self.vectors @ qv[0]).tolist()
            dense = dict(enumerate(sims))
        bm = self.bm25.scores(query)
        top_bm = max(bm) or 1.0
        named = {m.group(0).upper() for m in _ID_RE.finditer(query)}
        scored = []
        for i, d in enumerate(self.docs):
            if collections and d.collection not in collections:
                continue
            s = 0.6 * max(0.0, dense.get(i, 0.0)) + 0.4 * (bm[i] / top_bm)
            if named and (d.source.upper() in named or d.doc_id.upper().split("-C")[0] in named):
                s += 0.6  # the question names this document: exact match dominates
            if prefer and d.doc_id.startswith(prefer):
                s += 0.05
            scored.append((s, i))  # rank on the raw score; clip only for reporting
        scored.sort(reverse=True)
        out, seen, blocked = [], set(), set()
        for s, i in scored:
            d = self.docs[i]
            if d.doc_id in seen:
                continue
            seen.add(d.doc_id)
            if allowed is not None and not allowed(d):
                key = d.source or d.doc_id
                if withheld is not None and len(out) < top_k and s >= 0.25 and key not in blocked:
                    blocked.add(key)
                    withheld.append(d)
                continue
            out.append(RetrievedChunk(chunk_id=d.doc_id, document_id=d.source or d.doc_id, title=d.title,
                                      text=d.text[:900], score=round(min(1.0, s), 4), data_status=d.data_status))
            if len(out) >= top_k:
                break
        return out
