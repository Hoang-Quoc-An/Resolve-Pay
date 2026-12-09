"""Contract tests for the production LLM fallback order."""

import sys
from types import ModuleType, SimpleNamespace

from src.services import llm_provider


def _settings(**overrides):
    values = {
        "mistral_api_key": "mistral-key",
        "mistral_model": "mistral-small-2603",
        "openai_api_key": "openai-key",
        "openai_model": "gpt-5.6-terra",
        "gemini_api_key": "gemini-key",
        "gemini_model": "gemini-2.5-flash",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _provider_module(module_name, class_name, provider_name, calls, *, result=None, error=None):
    module = ModuleType(module_name)

    class FakeChat:
        def __init__(self, **kwargs):
            calls.append((provider_name, "init", kwargs))

        def invoke(self, prompt):
            calls.append((provider_name, "invoke", prompt))
            if error is not None:
                raise error
            return SimpleNamespace(content=result)

    setattr(module, class_name, FakeChat)
    return module


def test_fallback_order_is_mistral_then_openai_then_gemini(monkeypatch):
    calls = []
    monkeypatch.setattr(llm_provider, "get_settings", _settings)
    monkeypatch.setitem(
        sys.modules,
        "langchain_mistralai",
        _provider_module(
            "langchain_mistralai",
            "ChatMistralAI",
            "mistral",
            calls,
            error=RuntimeError("mistral unavailable"),
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "langchain_openai",
        _provider_module(
            "langchain_openai",
            "ChatOpenAI",
            "openai",
            calls,
            error=RuntimeError("openai unavailable"),
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "langchain_google_genai",
        _provider_module(
            "langchain_google_genai",
            "ChatGoogleGenerativeAI",
            "gemini",
            calls,
            result="gemini response",
        ),
    )

    assert llm_provider.invoke_chat("xin chào") == "gemini response"
    assert [item[0] for item in calls if item[1] == "invoke"] == ["mistral", "openai", "gemini"]


def test_gemini_text_blocks_preserve_json_and_skip_metadata(monkeypatch):
    monkeypatch.setattr(llm_provider, "get_settings", lambda: _settings(mistral_api_key="", openai_api_key=""))
    monkeypatch.setitem(
        sys.modules,
        "langchain_google_genai",
        _provider_module(
            "langchain_google_genai",
            "ChatGoogleGenerativeAI",
            "gemini",
            [],
            result=[
                {"type": "reasoning", "text": "internal"},
                {"type": "text", "text": '{"category":', "extras": {"signature": "ignored"}},
                {"type": "text", "text": '"chuyen_nham"}'},
            ],
        ),
    )

    assert llm_provider.invoke_chat("chuyển nhầm") == '{"category":"chuyen_nham"}'


def test_openai_terra_short_circuits_before_gemini(monkeypatch):
    calls = []
    monkeypatch.setattr(llm_provider, "get_settings", _settings)
    monkeypatch.setitem(
        sys.modules,
        "langchain_mistralai",
        _provider_module(
            "langchain_mistralai",
            "ChatMistralAI",
            "mistral",
            calls,
            error=RuntimeError("mistral unavailable"),
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "langchain_openai",
        _provider_module("langchain_openai", "ChatOpenAI", "openai", calls, result="openai response"),
    )
    monkeypatch.setitem(
        sys.modules,
        "langchain_google_genai",
        _provider_module(
            "langchain_google_genai",
            "ChatGoogleGenerativeAI",
            "gemini",
            calls,
            result="gemini response",
        ),
    )

    assert llm_provider.invoke_chat("xin chào") == "openai response"
    assert [item[0] for item in calls if item[1] == "invoke"] == ["mistral", "openai"]
    openai_kwargs = next(item[2] for item in calls if item[:2] == ("openai", "init"))
    assert openai_kwargs == {
        "model": "gpt-5.6-terra",
        "api_key": "openai-key",
        "reasoning_effort": "low",
    }


def test_llm_available_accepts_each_configured_provider(monkeypatch):
    for key in ("mistral_api_key", "openai_api_key", "gemini_api_key"):
        values = {name: "" for name in ("mistral_api_key", "openai_api_key", "gemini_api_key")}
        values[key] = "configured"
        monkeypatch.setattr(llm_provider, "get_settings", lambda values=values: _settings(**values))
        assert llm_provider.llm_available() is True
