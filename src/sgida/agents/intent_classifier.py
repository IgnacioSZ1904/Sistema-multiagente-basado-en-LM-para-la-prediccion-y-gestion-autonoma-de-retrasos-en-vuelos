"""
src/sgida/agents/intent_classifier.py
=====================================
Clasificador de intención del supervisor (evolutivo B11-supervisor-hibrido).

Una única llamada LLM con salida estructurada lee la consulta y devuelve:

- la **intención**: "general", "vuelo" o "fuera_de_dominio";
- si es un vuelo, sus **datos** (aerolínea, origen, destino, mes y hora).

Los datos pasan por la normalización de B15 (`normalize_tool_args`), la
misma que se aplica a los argumentos de las tools: «SW» → «WN», «DFW» →
«Dallas/Fort Worth, TX», y el mes y la hora se descartan si la consulta
no menciona ninguno. Solo si quedan los cinco datos válidos se construye
un `flight_context`; si no, el analítico extrae el vuelo como antes.

El LLM propone y el código decide: la intención sale de una lista
cerrada y, ante cualquier fallo, `classify_intent` devuelve None y el
supervisor sigue el flujo determinista de siempre.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Literal, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from sgida.config.logging_config import get_logger
from sgida.config.llm import get_tool_llm, invoke_structured, unavailable_reason
from sgida.graph.state import FlightContext
from sgida.prompts.intent_prompt import INTENT_SYSTEM_PROMPT
from sgida.tools.normalization import (
    NormalizationError,
    looks_chained,
    months_named,
    normalize_tool_args,
    parse_time,
)

logger = get_logger("intent_classifier")

INTENT_GENERAL = "general"
INTENT_FLIGHT = "vuelo"
INTENT_OUT_OF_DOMAIN = "fuera_de_dominio"
INTENTS = (INTENT_GENERAL, INTENT_FLIGHT, INTENT_OUT_OF_DOMAIN)

_FLIGHT_FIELDS = ("airline", "origin", "destination", "month", "scheduled_dep")


class IntentOutput(BaseModel):
    """Salida estructurada del clasificador (lo que rellena el LLM)."""

    intent: Literal["general", "vuelo", "fuera_de_dominio"] = Field(
        description='"general" | "vuelo" | "fuera_de_dominio"'
    )
    airline: Optional[str] = Field(default=None, description="Código de 2 caracteres o nombre; vacío si no aparece.")
    origin: Optional[str] = Field(default=None, description='"Ciudad, ST" o código IATA; vacío si no aparece.')
    destination: Optional[str] = Field(default=None, description='"Ciudad, ST" o código IATA; vacío si no aparece.')
    month: Optional[str] = Field(default=None, description="Mes 1-12 de la fecha; vacío si no aparece.")
    scheduled_dep: Optional[str] = Field(default=None, description='Hora "HH:MM" en 24 h; vacío si no aparece.')
    chained: bool = Field(
        default=False,
        description="true si hace falta el resultado de una consulta para hacer la siguiente.",
    )
    reason: str = Field(default="", description="Motivo de la clasificación, en una frase corta.")


@dataclass
class IntentResult:
    """Resultado ya validado en código."""

    intent: str
    flight_context: Optional[FlightContext] = None
    notes: list[str] = field(default_factory=list)
    # B16: la consulta encadena tools (el analítico permite varios turnos).
    chained: bool = False


def _build_flight_context(output: IntentOutput, query: str, notes: list[str]) -> Optional[FlightContext]:
    """
    FlightContext a partir de los datos del LLM, normalizados con B15.
    None si falta alguno de los cinco datos o no se puede normalizar sin
    adivinar (entonces el analítico lo resuelve con su ReAct).
    """
    args = {f: getattr(output, f) for f in _FLIGHT_FIELDS if getattr(output, f) not in (None, "")}
    if not {"airline", "origin", "destination"} <= set(args):
        return None
    try:
        normalized, changes = normalize_tool_args("get_flight_historical_stats", args, query)
    except NormalizationError as exc:
        notes.append(f"datos del vuelo no normalizables: {exc}")
        return None
    notes.extend(changes)
    if any(normalized.get(f) in (None, "") for f in _FLIGHT_FIELDS):
        return None
    named = months_named(query)
    if named and int(normalized["month"]) not in named:
        # El LLM leyó mal la fecha («12 ago» → 12). Sin flight_context, el
        # analítico lo resuelve con su ReAct en vez de ir por la ruta directa.
        notes.append(f"mes {normalized['month']} descartado: la consulta nombra {sorted(named)}")
        return None
    return FlightContext(
        airline=normalized["airline"],
        origin=normalized["origin"],
        destination=normalized["destination"],
        month=int(normalized["month"]),
        scheduled_dep=parse_time(normalized["scheduled_dep"]),
    )


def classify_intent(query: str, raise_errors: bool = False) -> Optional[IntentResult]:
    """
    Clasifica la consulta. Devuelve None si el LLM no está disponible o la
    llamada falla: el supervisor sigue entonces el flujo determinista.

    `raise_errors=True` propaga el error en lugar de devolver None. Lo usa
    la etapa `intent` del eval set, que necesita ver los límites de Groq
    para esperar y reintentar.
    """
    reason = unavailable_reason()
    if reason:
        if raise_errors:
            raise RuntimeError(reason)
        return None

    start = time.perf_counter()
    try:
        output, tokens = invoke_structured(get_tool_llm(), IntentOutput, [
            SystemMessage(content=INTENT_SYSTEM_PROMPT),
            HumanMessage(content=f"Consulta del operador: {query}"),
        ])
        if not isinstance(output, IntentOutput):
            dump = getattr(output, "model_dump", None)
            output = IntentOutput.model_validate(dump() if callable(dump) else dict(output))
    except Exception as exc:  # noqa: BLE001
        if raise_errors:
            raise
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.warning("Clasificador de intención -> ERROR tras %.0f ms (%s); flujo determinista.", elapsed_ms, exc)
        return None

    elapsed_ms = (time.perf_counter() - start) * 1000
    notes: list[str] = []
    flight_context = (
        _build_flight_context(output, query, notes) if output.intent == INTENT_FLIGHT else None
    )
    chained = bool(output.chained)
    if output.intent == "general" and not chained and looks_chained(query):
        # Red de seguridad (B23): el LLM no siempre marca las encadenadas.
        chained = True
        notes.append("encadenada detectada por reglas")
    logger.info(
        "Clasificador de intención -> %s%s en %.0f ms%s | vuelo=%s | %s",
        output.intent, " (encadenada)" if chained else "", elapsed_ms, tokens,
        flight_context or "—", output.reason,
    )
    if notes:
        logger.info("Clasificador de intención: %s", "; ".join(notes))
    return IntentResult(intent=output.intent, flight_context=flight_context, notes=notes,
                        chained=chained)
