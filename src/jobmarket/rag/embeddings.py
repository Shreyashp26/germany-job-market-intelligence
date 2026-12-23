"""Turn text into vectors, so that texts with similar meaning end up close together.

Two embedders with the same two methods (`fit` then `embed`):

* TfidfSvdEmbedder: no download, no account, works offline. It weights words by how special they are
  (TF-IDF) and squeezes the result into 128 numbers (SVD, also called LSA). It captures "these words
  travel together" (data engineer ~ pipelines ~ ETL), but it is not a neural model.
* OllamaEmbedder: a neural embedding model running on your own computer through Ollama
  (for example `ollama pull nomic-embed-text`). Better at meaning; needs Ollama installed.
"""
from __future__ import annotations

import json
import pickle
import urllib.request
from pathlib import Path


def _normalise(matrix):
    import numpy as np

    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


class TfidfSvdEmbedder:
    name = "tfidf-svd"

    def __init__(self, dimensions: int = 128):
        self.dimensions = dimensions
        self.vectorizer = None
        self.svd = None

    def fit(self, texts: list[str]) -> TfidfSvdEmbedder:
        from sklearn.decomposition import TruncatedSVD
        from sklearn.feature_extraction.text import TfidfVectorizer

        self.vectorizer = TfidfVectorizer(lowercase=True, sublinear_tf=True, min_df=2, max_df=0.6,
                                          ngram_range=(1, 2), max_features=60000)
        matrix = self.vectorizer.fit_transform(texts)
        dims = max(2, min(self.dimensions, matrix.shape[0] - 1, matrix.shape[1] - 1))
        self.svd = TruncatedSVD(n_components=dims, random_state=0).fit(matrix)
        return self

    def embed(self, texts: list[str]) -> list[list[float]]:
        if self.vectorizer is None:
            raise RuntimeError("fit the embedder first, or load a saved one")
        reduced = self.svd.transform(self.vectorizer.transform(texts))
        return _normalise(reduced).astype("float32").tolist()

    def save(self, path: Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as handle:
            pickle.dump({"dimensions": self.dimensions, "vectorizer": self.vectorizer, "svd": self.svd}, handle)

    @classmethod
    def load(cls, path: Path) -> TfidfSvdEmbedder:
        with open(path, "rb") as handle:  # a file this program wrote itself; never load one from elsewhere
            state = pickle.load(handle)
        embedder = cls(state["dimensions"])
        embedder.vectorizer, embedder.svd = state["vectorizer"], state["svd"]
        return embedder


class OllamaEmbedder:
    """Neural embeddings from a local Ollama server (default http://localhost:11434)."""

    def __init__(self, model: str = "nomic-embed-text", host: str = "http://localhost:11434", post=None):
        self.name = f"ollama:{model}"
        self.model, self.host = model, host.rstrip("/")
        self._post = post or self._http_post

    def _http_post(self, path: str, payload: dict) -> dict:
        request = urllib.request.Request(
            f"{self.host}{path}", data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.loads(response.read())

    def fit(self, texts: list[str]) -> OllamaEmbedder:
        return self  # a pretrained model needs no fitting

    def embed(self, texts: list[str]) -> list[list[float]]:
        import numpy as np

        vectors = []
        for start in range(0, len(texts), 32):
            batch = texts[start:start + 32]
            vectors.extend(self._post("/api/embed", {"model": self.model, "input": batch})["embeddings"])
        return _normalise(np.array(vectors, dtype="float32")).tolist()
