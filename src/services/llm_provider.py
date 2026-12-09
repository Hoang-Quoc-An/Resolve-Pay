"""Production chat fallback: Mistral → OpenAI → Gemini."""

from __future__ import annotations

from src.config import get_settings


def llm_available() -> bool:
    settings = get_settings()
    return bool(settings.mistral_api_key or settings.openai_api_key or settings.gemini_api_key)


def invoke_chat(prompt: str, *, temperature: float = 0.0) -> str:
    """Gọi provider theo thứ tự; không có key/provider khả dụng thì ném RuntimeError."""
    settings = get_settings()
    attempts = []
    if settings.mistral_api_key:
        attempts.append(
            lambda: (
                __import__("langchain_mistralai", fromlist=["ChatMistralAI"])
                .ChatMistralAI(
                    model=settings.mistral_model,
                    api_key=settings.mistral_api_key,
                    temperature=temperature,
                )
                .invoke(prompt)
            )
        )
    if settings.openai_api_key:
        attempts.append(
            lambda: (
                __import__("langchain_openai", fromlist=["ChatOpenAI"])
                .ChatOpenAI(
                    model=settings.openai_model,
                    api_key=settings.openai_api_key,
                    # Terra is the quality/cost tier. Low reasoning keeps this
                    # fallback responsive for classification and support chat.
                    reasoning_effort="low",
                )
                .invoke(prompt)
            )
        )
    if settings.gemini_api_key:
        attempts.append(
            lambda: (
                __import__("langchain_google_genai", fromlist=["ChatGoogleGenerativeAI"])
                .ChatGoogleGenerativeAI(
                    model=settings.gemini_model,
                    google_api_key=settings.gemini_api_key,
                    temperature=temperature,
                )
                .invoke(prompt)
            )
        )
    last_error: Exception | None = None
    for attempt in attempts:
        try:
            content = attempt().content
            # Gemini 3 trả về nhiều khối, có thể kèm thông tin ngoài văn bản.
            if isinstance(content, list):
                content = "".join(
                    block if isinstance(block, str) else block["text"]
                    for block in content
                    if isinstance(block, str)
                    or (isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str))
                )
            if not isinstance(content, str) or not content.strip():
                raise ValueError("LLM response contained no text")
            return content
        except Exception as exc:  # provider failure must fall through to the next provider
            last_error = exc
    raise RuntimeError("No configured LLM provider is available") from last_error
