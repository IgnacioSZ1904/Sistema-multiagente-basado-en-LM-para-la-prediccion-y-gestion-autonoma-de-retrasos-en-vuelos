"""
tests/unit/test_llm_factory.py
==============================
Proveedor de LLM configurable (evolutivo B13-proveedor-llm-configurable).
Nunca se llama a un LLM real: solo se comprueba qué objeto se crea y con
qué parámetros, y cómo se informa de que el LLM no está disponible.
"""

from __future__ import annotations

import logging
from unittest.mock import MagicMock, patch

import httpx
import pytest
from langchain_groq import ChatGroq
from langchain_ollama import ChatOllama
from pydantic import BaseModel

from sgida.config import llm
from sgida.config.settings import Settings

FAKE_KEY = "gsk_clave_de_prueba_123"


@pytest.fixture(autouse=True)
def _fresh_cache():
    llm.get_llm.cache_clear()
    llm.get_tool_llm.cache_clear()
    yield
    llm.get_llm.cache_clear()
    llm.get_tool_llm.cache_clear()


def _use(monkeypatch, provider, key=""):
    monkeypatch.setattr(Settings, "LLM_PROVIDER", provider)
    monkeypatch.setattr(Settings, "GROQ_API_KEY", key)


class TestProvider:
    def test_unknown_provider_is_rejected(self, monkeypatch):
        _use(monkeypatch, "openai")
        with pytest.raises(llm.LLMConfigError, match="LLM_PROVIDER"):
            llm.provider()
        assert "LLM_PROVIDER" in llm.unavailable_reason()

    def test_groq_is_external_and_ollama_is_not(self, monkeypatch):
        _use(monkeypatch, "groq", FAKE_KEY)
        assert llm.is_external() and llm.model_name() == Settings.GROQ_MODEL
        _use(monkeypatch, "ollama")
        assert not llm.is_external() and llm.model_name() == Settings.OLLAMA_MODEL


class TestFactory:
    def test_groq_builds_chatgroq_with_settings(self, monkeypatch):
        _use(monkeypatch, "groq", FAKE_KEY)
        model = llm.get_llm()
        assert isinstance(model, ChatGroq)
        assert model.model_name == Settings.GROQ_MODEL
        assert model.max_tokens == Settings.LLM_MAX_TOKENS
        assert model.max_retries == Settings.GROQ_MAX_RETRIES

    def test_tool_llm_uses_the_smaller_token_limit(self, monkeypatch):
        _use(monkeypatch, "groq", FAKE_KEY)
        assert llm.get_tool_llm().max_tokens == Settings.LLM_MAX_TOKENS_TOOLS

    def test_ollama_builds_chatollama(self, monkeypatch):
        _use(monkeypatch, "ollama")
        model = llm.get_llm()
        assert isinstance(model, ChatOllama)
        assert model.model == Settings.OLLAMA_MODEL
        assert model.num_predict == Settings.LLM_MAX_TOKENS

    def test_groq_without_key_fails_with_clear_message(self, monkeypatch):
        _use(monkeypatch, "groq")
        with pytest.raises(llm.LLMConfigError, match="GROQ_API_KEY"):
            llm.get_llm()


class TestAvailability:
    def test_groq_available_only_with_key(self, monkeypatch):
        _use(monkeypatch, "groq")
        assert not llm.llm_available()
        assert "console.groq.com" in llm.unavailable_reason()
        _use(monkeypatch, "groq", FAKE_KEY)
        assert llm.llm_available()

    def test_groq_check_makes_no_network_call(self, monkeypatch):
        _use(monkeypatch, "groq", FAKE_KEY)
        with patch.object(httpx, "get") as get:
            llm.unavailable_reason()
        get.assert_not_called()

    def test_ollama_down_gives_reason(self, monkeypatch):
        _use(monkeypatch, "ollama")
        with patch.object(httpx, "get", side_effect=httpx.ConnectError("caído")):
            assert "Ollama no responde" in llm.unavailable_reason()

    def test_ollama_up_is_available(self, monkeypatch):
        _use(monkeypatch, "ollama")
        with patch.object(httpx, "get", return_value=MagicMock(is_success=True)):
            assert llm.llm_available()


class TestKeyNeverLeaks:
    def test_key_not_in_reasons_logs_or_repr(self, monkeypatch, caplog):
        _use(monkeypatch, "groq", FAKE_KEY)
        with caplog.at_level(logging.DEBUG):
            model = llm.get_llm()
            reason = llm.unavailable_reason()
        assert FAKE_KEY not in caplog.text
        assert FAKE_KEY not in str(reason)
        assert FAKE_KEY not in repr(model)


class _Schema(BaseModel):
    text: str


class TestTokenUsage:
    def test_formats_usage(self):
        message = MagicMock(usage_metadata={"input_tokens": 1200, "output_tokens": 80})
        assert llm.token_usage(message) == " · tokens 1200 entrada / 80 salida"

    def test_empty_when_provider_does_not_report(self):
        assert llm.token_usage(object()) == ""

    def test_invoke_structured_returns_parsed_and_tokens(self):
        raw = MagicMock(usage_metadata={"input_tokens": 10, "output_tokens": 5})
        model = MagicMock()
        model.with_structured_output.return_value.invoke.return_value = {
            "raw": raw, "parsed": _Schema(text="hola"), "parsing_error": None}
        parsed, tokens = llm.invoke_structured(model, _Schema, [])
        assert parsed == _Schema(text="hola") and "10 entrada" in tokens
        model.with_structured_output.assert_called_once_with(_Schema, include_raw=True)

    def test_invoke_structured_raises_parsing_error(self):
        model = MagicMock()
        model.with_structured_output.return_value.invoke.return_value = {
            "raw": None, "parsed": None, "parsing_error": ValueError("JSON inválido")}
        with pytest.raises(ValueError, match="JSON inválido"):
            llm.invoke_structured(model, _Schema, [])
