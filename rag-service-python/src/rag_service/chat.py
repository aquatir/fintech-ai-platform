from dataclasses import dataclass
from typing import Protocol

import httpx


@dataclass(frozen=True)
class ChatResult:
    """Chat completion content plus optional Ollama token usage."""

    content: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class ChatClient(Protocol):
    @property
    def model(self) -> str: ...

    def chat(self, messages: list[dict[str, str]]) -> ChatResult: ...


class OllamaChatClient:
    """Calls Ollama's /api/chat endpoint directly over HTTP."""

    def __init__(
        self,
        base_url: str,
        model: str,
        timeout: float = 120.0,
        think: bool = False,
        num_ctx: int = 4096,
        num_predict: int = 512,
        temperature: float = 0.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._think = think
        self._num_ctx = num_ctx
        self._num_predict = num_predict
        self._temperature = temperature
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout)

    @property
    def model(self) -> str:
        return self._model

    def chat(self, messages: list[dict[str, str]]) -> ChatResult:
        response = self._client.post(
            f"{self._base_url}/api/chat",
            json={
                "model": self._model,
                "messages": messages,
                "stream": False,
                "think": self._think,
                "options": {
                    "num_ctx": self._num_ctx,
                    "num_predict": self._num_predict,
                    "temperature": self._temperature,
                },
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

        prompt_eval_count = payload.get("prompt_eval_count")
        eval_count = payload.get("eval_count")
        return ChatResult(
            content=content,
            input_tokens=prompt_eval_count if isinstance(prompt_eval_count, int) else None,
            output_tokens=eval_count if isinstance(eval_count, int) else None,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()
