from typing import Protocol

import httpx


class EmbeddingClient(Protocol):
    @property
    def dimensions(self) -> int: ...

    def embed(self, texts: list[str]) -> list[list[float]]: ...

    def embed_one(self, text: str) -> list[float]: ...


class OllamaEmbeddingClient:
    """Calls Ollama's /api/embed endpoint directly over HTTP."""

    def __init__(
        self,
        base_url: str,
        model: str,
        dimensions: int = 768,
        timeout: float = 120.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._dimensions = dimensions
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout)

    @property
    def dimensions(self) -> int:
        return self._dimensions

    @property
    def model(self) -> str:
        return self._model

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        response = self._client.post(
            f"{self._base_url}/api/embed",
            json={"model": self._model, "input": texts},
        )
        response.raise_for_status()
        payload = response.json()

        embeddings = payload.get("embeddings")
        if embeddings is None:
            # Older Ollama versions return a single "embedding" field.
            single = payload.get("embedding")
            embeddings = [single] if single is not None else None

        if embeddings is None or len(embeddings) != len(texts):
            raise RuntimeError(
                f"Ollama returned an unexpected embedding response for model '{self._model}'"
            )

        return [[float(value) for value in vector] for vector in embeddings]

    def embed_one(self, text: str) -> list[float]:
        return self.embed([text])[0]

    def close(self) -> None:
        if self._owns_client:
            self._client.close()
