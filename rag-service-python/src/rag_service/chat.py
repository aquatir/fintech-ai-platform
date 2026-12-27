from typing import Protocol

import httpx


class ChatClient(Protocol):
    @property
    def model(self) -> str: ...

    def chat(self, messages: list[dict[str, str]]) -> str: ...


class OllamaChatClient:
    """Calls Ollama's /api/chat endpoint directly over HTTP."""

    def __init__(
        self,
        base_url: str,
        model: str,
        timeout: float = 120.0,
        think: bool = False,
        client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._think = think
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout)

    @property
    def model(self) -> str:
        return self._model

    def chat(self, messages: list[dict[str, str]]) -> str:
        response = self._client.post(
            f"{self._base_url}/api/chat",
            json={
                "model": self._model,
                "messages": messages,
                "stream": False,
                "think": self._think,
            },
        )
        response.raise_for_status()
        payload = response.json()

        message = payload.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise RuntimeError(
                f"Ollama returned an unexpected chat response for model '{self._model}'"
            )
        return content

    def close(self) -> None:
        if self._owns_client:
            self._client.close()
