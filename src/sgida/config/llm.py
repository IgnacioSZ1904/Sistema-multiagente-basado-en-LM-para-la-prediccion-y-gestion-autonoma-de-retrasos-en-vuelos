"""
src/sgida/config/llm.py
=======================
Creación del LLM según el proveedor configurado (evolutivo
B13-proveedor-llm-configurable).

  - `LLM_PROVIDER=groq` (por defecto): `ChatGroq`, API en la nube. Muy
    rápido; necesita `GROQ_API_KEY` y envía las consultas a un servicio
    externo.
  - `LLM_PROVIDER=ollama`: `ChatOllama`, modelo local. Todo se queda en
    la máquina, pero en CPU cada llamada tarda decenas de segundos.

Los agentes no saben qué proveedor hay detrás: piden `get_llm()` o
`get_tool_llm()` y usan la interfaz común de LangChain (`invoke`,
`bind_tools`, `with_structured_output`).
"""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from typing import Any

import httpx

from sgida.config.settings import Settings

logger = logging.getLogger(__name__)

PROVIDERS = ("groq", "ollama")


class LLMConfigError(ValueError):
    """Configuración del LLM inválida (proveedor desconocido, falta la clave...)."""


def provider() -> str:
    """Proveedor activo, validado."""
    name = Settings.LLM_PROVIDER
    if name not in PROVIDERS:
        raise LLMConfigError(
            f"LLM_PROVIDER='{name}' no es válido; usa uno de: {', '.join(PROVIDERS)}."
        )
    return name


def model_name() -> str:
    """Modelo del proveedor activo."""
    return Settings.GROQ_MODEL if provider() == "groq" else Settings.OLLAMA_MODEL


def is_external() -> bool:
    """True si las consultas salen a un servicio externo (lo avisa la interfaz)."""
    return provider() == "groq"


def unavailable_reason() -> str | None:
    """
    Por qué no se puede usar el LLM ahora mismo, o None si se puede.
    Groq: basta con que haya clave (comprobarla con una petición gastaría
    parte del límite diario; si es inválida, la primera llamada falla y
    el agente lo registra). Ollama: el servidor local debe responder.
    """
    try:
        name = provider()
    except LLMConfigError as exc:
        return str(exc)

    if name == "groq":
        if not Settings.GROQ_API_KEY:
            return (
                "Falta GROQ_API_KEY en .env: créala gratis en https://console.groq.com/keys "
                "o usa LLM_PROVIDER=ollama para trabajar en local."
            )
        return None

    try:
        response = httpx.get(
            f"{Settings.OLLAMA_BASE_URL}/api/tags",
            timeout=5.0,
        )
        if response.is_success:
            return None
    except httpx.HTTPError:
        pass
    return (
        f"Ollama no responde en {Settings.OLLAMA_BASE_URL}: ábrelo (y descarga el modelo con "
        f"`ollama pull {Settings.OLLAMA_MODEL}`) o usa LLM_PROVIDER=groq."
    )


def llm_available() -> bool:
    return unavailable_reason() is None


def physical_cores() -> int:
    """
    Núcleos físicos de la CPU (evolutivo B14-qwen-local-cpu), para
    `num_thread` de Ollama. Los núcleos lógicos del hyperthreading no
    aceleran la inferencia y pueden frenarla. Con `psutil` (opcional) se
    leen los físicos; sin él, se aproxima como lógicos / 2.
    """
    try:
        import psutil

        cores = psutil.cpu_count(logical=False)
        if cores:
            return cores
    except ImportError:
        pass
    return max(1, (os.cpu_count() or 2) // 2)


def ollama_num_thread() -> int:
    """`OLLAMA_NUM_THREAD` si se ha fijado (> 0); si no, los núcleos físicos."""
    return Settings.OLLAMA_NUM_THREAD if Settings.OLLAMA_NUM_THREAD > 0 else physical_cores()


def groq_reasoning_kwargs() -> dict[str, str]:
    """
    `reasoning_effort` solo para los modelos gpt-oss, que son los que lo
    admiten con esos valores; a otros modelos de Groq se lo rechazaría la API
    (evolutivo B10-evaluacion-llm).
    """
    if Settings.GROQ_REASONING_EFFORT and Settings.GROQ_MODEL.startswith("openai/gpt-oss"):
        return {"reasoning_effort": Settings.GROQ_REASONING_EFFORT}
    return {}


def _build(max_tokens: int) -> Any:
    name = provider()
    if name == "groq":
        if not Settings.GROQ_API_KEY:
            raise LLMConfigError(unavailable_reason())
        from langchain_groq import ChatGroq

        return ChatGroq(
            model=Settings.GROQ_MODEL,
            api_key=Settings.GROQ_API_KEY,
            temperature=Settings.LLM_TEMPERATURE,
            max_tokens=max_tokens,
            timeout=Settings.GROQ_REQUEST_TIMEOUT,
            max_retries=Settings.GROQ_MAX_RETRIES,
            **groq_reasoning_kwargs(),
        )

    from langchain_ollama import ChatOllama

    return ChatOllama(
        model=Settings.OLLAMA_MODEL,
        base_url=Settings.OLLAMA_BASE_URL,
        temperature=Settings.LLM_TEMPERATURE,
        num_predict=max_tokens,
        # Cuánto tiempo mantiene Ollama el modelo en memoria entre llamadas;
        # sin esto lo descarga entre turnos del grafo y cada llamada recarga.
        keep_alive=Settings.OLLAMA_KEEP_ALIVE,
        # Rendimiento en CPU (evolutivo B14-qwen-local-cpu): ventana de
        # contexto fija, hilos = núcleos físicos y sin modo de razonamiento.
        num_ctx=Settings.OLLAMA_NUM_CTX,
        num_thread=ollama_num_thread(),
        reasoning=Settings.OLLAMA_REASONING,
        client_kwargs={
            "timeout": httpx.Timeout(Settings.OLLAMA_REQUEST_TIMEOUT, connect=Settings.LLM_CONNECT_TIMEOUT)
        },
    )


@lru_cache(maxsize=1)
def get_llm() -> Any:
    """LLM para redactar (disruption_agent, communication_agent). Cacheado."""
    return _build(Settings.LLM_MAX_TOKENS)


@lru_cache(maxsize=1)
def get_tool_llm() -> Any:
    """
    LLM para el bucle de tools de analytical_agent. Mismo modelo, pero con
    un máximo de tokens mucho menor (LLM_MAX_TOKENS_TOOLS): esos turnos solo
    deciden qué tool llamar, nunca redactan.
    """
    return _build(Settings.LLM_MAX_TOKENS_TOOLS)


def token_usage(message: Any) -> str:
    """
    «entrada/salida tokens» de una respuesta, para el log, o "" si el
    proveedor no lo informa. Sirve para medir el consumo frente a los
    límites de Groq (8.000 tokens/min en el plan gratuito).
    """
    usage = getattr(message, "usage_metadata", None)
    if not isinstance(usage, dict) or "input_tokens" not in usage:
        return ""
    _warn_if_context_nearly_full(usage["input_tokens"])
    return f" · tokens {usage['input_tokens']} entrada / {usage.get('output_tokens', 0)} salida"


# Avisar a partir de este uso de la ventana de contexto de Ollama.
CONTEXT_WARNING_RATIO = 0.8


def _warn_if_context_nearly_full(input_tokens: int) -> None:
    """
    Con Ollama, si el prompt se acerca a `num_ctx`, el modelo puede recortar
    el principio del prompt SIN avisar (y perder las instrucciones). Este
    aviso lo hace visible en el log (evolutivo B14-qwen-local-cpu).
    """
    if Settings.LLM_PROVIDER != "ollama":
        return
    limit = Settings.OLLAMA_NUM_CTX
    if input_tokens > CONTEXT_WARNING_RATIO * limit:
        logger.warning(
            "El prompt ocupa %d de %d tokens de contexto (OLLAMA_NUM_CTX): "
            "súbelo si las respuestas pierden instrucciones.",
            input_tokens, limit,
        )


def invoke_structured(llm: Any, schema: type, messages: list) -> tuple[Any, str]:
    """
    `llm.with_structured_output(schema)` + `invoke`, devolviendo también
    los tokens usados. Con `include_raw=True` LangChain devuelve
    {"raw": mensaje original, "parsed": objeto, "parsing_error": ...}: así
    se leen los tokens sin cambiar lo que recibe el agente.
    """
    result = llm.with_structured_output(schema, include_raw=True).invoke(messages)
    if isinstance(result, dict) and "parsed" in result:
        if result.get("parsing_error") is not None:
            raise result["parsing_error"]
        return result["parsed"], token_usage(result.get("raw"))
    return result, ""
