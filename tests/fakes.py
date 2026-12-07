from __future__ import annotations

from typing import Any

from app.documents import Chunk
from app.llm.openai_client import AssistantMessage


class FakeChatModel:
    """Testlerde kullanılan sahte model; gerçek API çağrısı yapmaz."""

    model = "fake-model"

    def __init__(self, responses: list[AssistantMessage | Exception]):
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def complete(self, messages, tools=None, tool_choice=None, response_format=None):
        self.calls.append(
            {
                "messages": list(messages),
                "tools": tools,
                "tool_choice": tool_choice,
                "response_format": response_format,
            }
        )
        if not self.responses:
            raise AssertionError("FakeChatModel: beklenmeyen ek çağrı")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def make_chunk(
    chunk_id: str,
    doc_path: str,
    text: str,
    heading: tuple[str, ...] = ("Belge",),
    start_line: int = 1,
    end_line: int = 5,
) -> Chunk:
    return Chunk(
        chunk_id=chunk_id,
        doc_path=doc_path,
        doc_title=doc_path,
        heading_path=heading,
        start_line=start_line,
        end_line=end_line,
        text=text,
    )
