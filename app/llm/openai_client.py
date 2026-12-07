from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Protocol


class LLMError(RuntimeError):
    """Model çağrısı başarısız olduğunda yükseltilir."""


class MissingAPIKeyError(LLMError):
    """OPENAI_API_KEY tanımlı değilse yükseltilir."""


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class TokenUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cached_input_tokens: int | None = None

    def to_dict(self) -> dict[str, int | None]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "cached_input_tokens": self.cached_input_tokens,
        }


@dataclass(frozen=True)
class AssistantMessage:
    content: str | None
    tool_calls: tuple[ToolCall, ...] = field(default_factory=tuple)
    usage: TokenUsage | None = None


class ChatModel(Protocol):
    model: str

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> AssistantMessage:
        ...


class OpenAIChatModel:
    """OpenAI Chat Completions API'sine gerçek bağlantı.

    Model adı yapılandırılabilir. Erişim hatasında başka bir modele sessizce
    geçilmez; hata çağırana iletilir.
    """

    def __init__(self, model: str, api_key: str | None = None, client: Any | None = None):
        self.model = model
        self._api_key = (api_key or os.environ.get("OPENAI_API_KEY", "")).strip()
        if client is None:
            if not self._api_key:
                raise MissingAPIKeyError(
                    "OPENAI_API_KEY tanımlı değil. Anahtarı ortam değişkenine veya "
                    "proje kökündeki .env dosyasına ekleyin."
                )
            try:
                from openai import OpenAI
            except ImportError as exc:
                raise LLMError(
                    "openai paketi kurulu değil. 'pip install -r requirements.txt' çalıştırın."
                ) from exc
            client = OpenAI(api_key=self._api_key)
        self._client = client

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> AssistantMessage:
        request: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.2,
        }
        if tools:
            request["tools"] = tools
        if tool_choice is not None:
            request["tool_choice"] = tool_choice
        if response_format is not None:
            request["response_format"] = response_format

        try:
            response = self._client.chat.completions.create(**request)
        except Exception as exc:  # OpenAI SDK hata türlerini burada soyutlarız.
            detail = _sanitize(str(exc), self._api_key)
            raise LLMError(
                f"OpenAI isteği başarısız oldu ({type(exc).__name__}): {detail}"
            ) from None

        choices = getattr(response, "choices", None) or []
        if not choices:
            raise LLMError("OpenAI boş yanıt döndürdü.")
        message = choices[0].message
        tool_calls = tuple(
            ToolCall(
                id=call.id,
                name=call.function.name,
                arguments=call.function.arguments or "{}",
            )
            for call in (getattr(message, "tool_calls", None) or [])
        )
        raw_usage = getattr(response, "usage", None)
        usage = None
        if raw_usage is not None:
            cached_input_tokens = None
            details = getattr(raw_usage, "prompt_tokens_details", None)
            if details is not None:
                raw_cached = getattr(details, "cached_tokens", None)
                if raw_cached is not None:
                    cached_input_tokens = int(raw_cached)
            usage = TokenUsage(
                prompt_tokens=int(getattr(raw_usage, "prompt_tokens", 0) or 0),
                completion_tokens=int(getattr(raw_usage, "completion_tokens", 0) or 0),
                total_tokens=int(getattr(raw_usage, "total_tokens", 0) or 0),
                cached_input_tokens=cached_input_tokens,
            )
        return AssistantMessage(content=message.content, tool_calls=tool_calls, usage=usage)


def _sanitize(text: str, secret: str) -> str:
    if secret:
        return text.replace(secret, "[gizli]")
    return text
