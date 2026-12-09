"""Điểm vào LLM dùng chung cho các tính năng không cần một provider cố định."""

from dataclasses import dataclass

from src.config import get_settings
from src.services.llm_provider import invoke_chat


@dataclass(frozen=True)
class LLMResponse:
    """Tương thích tối thiểu với kết quả ``.invoke()`` của LangChain."""

    content: str


class FallbackChatModel:
    """Bọc fallback Mistral → OpenAI → Gemini cho các service nghiệp vụ."""

    def invoke(self, prompt: str) -> LLMResponse:
        return LLMResponse(invoke_chat(prompt, temperature=get_settings().llm_temperature))


def get_llm() -> FallbackChatModel:
    return FallbackChatModel()
