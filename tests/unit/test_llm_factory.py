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

    def test_gpt_oss_gets_reasoning_effort(self, monkeypatch):
        _use(monkeypatch, "groq", FAKE_KEY)
        monkeypatch.setattr(Settings, "GROQ_MODEL", "openai/gpt-oss-120b")
        monkeypatch.setattr(Settings, "GROQ_REASONING_EFFORT", "low")
        assert llm.get_tool_llm().reasoning_effort == "low"

    @pytest.mark.parametrize("model,effort", [("llama-3.3-70b-versatile", "low"), ("openai/gpt-oss-20b", "")])
    def test_reasoning_effort_not_sent_when_not_applicable(self, monkeypatch, model, effort):
        _use(monkeypatch, "groq", FAKE_KEY)
        monkeypatch.setattr(Settings, "GROQ_MODEL", model)
        monkeypatch.setattr(Settings, "GROQ_REASONING_EFFORT", effort)
        assert llm.get_tool_llm().reasoning_effort is None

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


# ---------------------------------------------------------------------------
# Evolutivo B14-qwen-local-cpu: rendimiento de Ollama en CPU
# ---------------------------------------------------------------------------

class TestOllamaCpuSettings:
    def test_chatollama_gets_cpu_parameters(self, monkeypatch):
        _use(monkeypatch, "ollama")
        monkeypatch.setattr(Settings, "OLLAMA_NUM_CTX", 4096)
        monkeypatch.setattr(Settings, "OLLAMA_NUM_THREAD", 4)
        monkeypatch.setattr(Settings, "OLLAMA_REASONING", False)

        model = llm.get_llm()

        assert model.num_ctx == 4096
        assert model.num_thread == 4
        assert model.reasoning is False

    def test_num_thread_zero_means_physical_cores(self, monkeypatch):
        _use(monkeypatch, "ollama")
        monkeypatch.setattr(Settings, "OLLAMA_NUM_THREAD", 0)
        monkeypatch.setattr(llm, "physical_cores", lambda: 6)

        assert llm.get_llm().num_thread == 6

    def test_physical_cores_without_psutil_halves_logical(self, monkeypatch):
        import builtins

        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == "psutil":
                raise ImportError
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", fake_import)
        monkeypatch.setattr(llm.os, "cpu_count", lambda: 8)
        assert llm.physical_cores() == 4


class TestTimeoutsPerProvider:
    def test_ollama_uses_its_own_long_timeout(self, monkeypatch):
        _use(monkeypatch, "ollama")
        monkeypatch.setattr(Settings, "OLLAMA_REQUEST_TIMEOUT", 300.0)
        with patch("langchain_ollama.chat_models.ChatOllama.__init__", return_value=None) as init:
            llm.get_llm()
        timeout = init.call_args.kwargs["client_kwargs"]["timeout"]
        assert timeout.read == 300.0

    def test_groq_keeps_a_short_timeout(self, monkeypatch):
        _use(monkeypatch, "groq", FAKE_KEY)
        monkeypatch.setattr(Settings, "GROQ_REQUEST_TIMEOUT", 20.0)
        assert llm.get_llm().request_timeout == 20.0

    def test_old_llm_request_timeout_still_sets_groq_timeout(self, monkeypatch):
        # Compatibilidad con un .env anterior a B14 (antes era común a los dos).
        from sgida.config.settings import _groq_timeout_from_env

        monkeypatch.delenv("GROQ_REQUEST_TIMEOUT", raising=False)
        monkeypatch.setenv("LLM_REQUEST_TIMEOUT", "33")
        assert _groq_timeout_from_env() == 33.0
        monkeypatch.setenv("GROQ_REQUEST_TIMEOUT", "15")
        assert _groq_timeout_from_env() == 15.0


class TestContextWarning:
    def _message(self, input_tokens):
        return MagicMock(usage_metadata={"input_tokens": input_tokens, "output_tokens": 10})

    def test_warns_when_prompt_nearly_fills_ollama_context(self, monkeypatch, caplog):
        _use(monkeypatch, "ollama")
        monkeypatch.setattr(Settings, "OLLAMA_NUM_CTX", 4096)
        with caplog.at_level(logging.WARNING):
            llm.token_usage(self._message(3500))
        assert "OLLAMA_NUM_CTX" in caplog.text

    def test_no_warning_with_room_or_with_groq(self, monkeypatch, caplog):
        _use(monkeypatch, "ollama")
        monkeypatch.setattr(Settings, "OLLAMA_NUM_CTX", 4096)
        with caplog.at_level(logging.WARNING):
            llm.token_usage(self._message(2000))
            _use(monkeypatch, "groq", FAKE_KEY)
            llm.token_usage(self._message(8000))
        assert "OLLAMA_NUM_CTX" not in caplog.text
