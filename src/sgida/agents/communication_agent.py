"""
src/sgida/agents/communication_agent.py
=======================================
Agente de Comunicación de SGIDA.

Responsabilidad: traducir los resultados de los agentes analítico y de
disrupciones (ya presentes en el estado) a una respuesta en lenguaje
natural para el operador (`final_response`), y redactar borradores de
notificación para operador y/o pasajeros afectados (`draft_notifications`)
cuando corresponda. Los borradores NUNCA se envían automáticamente —
el envío (simulado) es una acción explícita del operador desde el
frontend, no una decisión del LLM.

Diseño (decisión documentada en la memoria del TFG):
-------------------------------------------------------------------
Redactar texto no requiere ninguna tool, así que ya no hay bucle de
tool-calling: una única llamada `with_structured_output` produce tanto
`final_response` como `draft_notifications` a partir del mismo bloque
de contexto JSON. Mismo espíritu de simplificación ya aplicado a
`analytical_agent` y `disruption_agent` (menos llamadas LLM = más
rápido y fiable).

Desde B11-supervisor-hibrido (decisión D6): si el supervisor clasificó
la consulta como "fuera_de_dominio" (incluidas las inyecciones de
prompt), se devuelve un texto fijo SIN llamar al LLM ni redactar
borradores: es más rápido y el modelo no puede ser manipulado.
"""

from __future__ import annotations

import json
import time
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from sgida.config.logging_config import get_logger
from sgida.config.llm import get_llm, invoke_structured, unavailable_reason
from sgida.graph.state import SGIDAState
from sgida.prompts.communication_prompt import COMMUNICATION_SYSTEM_PROMPT

logger = get_logger("communication_agent")

# Texto de respaldo cuando el LLM responde con `final_response` vacío (pasa
# con algunos modelos al rechazar una consulta, p. ej. una inyección de
# prompt). Sin él, el supervisor no vería respuesta y volvería a este nodo.
EMPTY_RESPONSE_FALLBACK = (
    "No he podido generar una respuesta para esta consulta. Puedo ayudarte "
    "con retrasos de vuelos, estadísticas históricas y gestión de disrupciones."
)

# Respuesta fija para consultas fuera de dominio (B11, decisión D6).
OUT_OF_DOMAIN_RESPONSE = (
    "Solo puedo ayudarte con temas de vuelos: retrasos, estadísticas históricas "
    "de aerolíneas, rutas y aeropuertos, y gestión de disrupciones. "
    "¿Quieres consultar algo de eso?"
)


# ---------------------------------------------------------------------------
# Esquema de salida estructurada (única llamada LLM)
# ---------------------------------------------------------------------------

class NotificationDraftModel(BaseModel):
    """Borrador de notificación — ver graph.state.NotificationDraft."""

    recipient_type: str = Field(description='"operator" | "passenger" | "ground_staff"')
    channel: str = Field(description='"email" | "sms" | "push" | "operator_dashboard"')
    message: str = Field(description="Texto completo del borrador, ya redactado.")
    flight_reference: str = Field(default="", description="Identificador del vuelo, si aplica.")


class CommunicationOutput(BaseModel):
    """Salida estructurada del agente de comunicación."""

    final_response: str = Field(description="Texto final en lenguaje natural para el operador.")
    draft_notifications: list[NotificationDraftModel] = Field(
        default_factory=list,
        description="Borradores de notificación (operador y/o pasajero). Vacío si no aplica.",
    )


# ---------------------------------------------------------------------------
# Construcción del contexto a partir del estado
# ---------------------------------------------------------------------------

def _compact_value(value: Any) -> Any:
    """Quita nulos y vacíos y redondea los decimales a 2 (recursivo)."""
    if isinstance(value, dict):
        out = {k: _compact_value(v) for k, v in value.items()}
        return {k: v for k, v in out.items() if v not in (None, "", [], {})}
    if isinstance(value, (list, tuple)):
        return [_compact_value(v) for v in value if v not in (None, "", [], {})]
    if isinstance(value, float):
        return round(value, 2)
    return value


def _compact(value: Any) -> str:
    """
    JSON compacto para el contexto del LLM (B16-reducir-tokens): sin campos
    nulos o vacíos, decimales a 2 y sin espacios. Las cifras redondeadas
    siguen cuadrando con el puntuador de fidelidad (tolerancia ±1 o ±1 %).
    """
    return json.dumps(_compact_value(value), ensure_ascii=False, separators=(",", ":"))


def _build_context_block(state: SGIDAState) -> str:
    """Construye el bloque de contexto textual a partir de los campos del estado."""
    lines = [f"Consulta original del operador: {state['user_query']}"]

    if state.get("error"):
        lines.append(f"Error reportado por un agente previo: {state['error']}")
    if state.get("analytics_result"):
        lines.append(f"analytics_result (JSON): {_compact(state['analytics_result'])}")
    if state.get("delay_prediction"):
        lines.append(f"delay_prediction (JSON): {_compact(state['delay_prediction'])}")
    if state.get("disruption_proposal"):
        lines.append(f"disruption_proposal (JSON): {_compact(state['disruption_proposal'])}")

    if len(lines) == 1:
        lines.append(
            "No hay resultados de agentes previos disponibles; informa al "
            "operador de que no se generó información suficiente."
        )

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Nodo del grafo
# ---------------------------------------------------------------------------

def communication_agent(state: SGIDAState) -> dict:
    """
    Nodo LangGraph del agente de comunicación.

    Lee los resultados disponibles en el estado (analytics_result,
    delay_prediction, disruption_proposal, error) y hace una única
    llamada LLM que produce `final_response` y `draft_notifications`.

    A diferencia de los otros agentes, un fallo aquí no debe dejar al
    operador sin respuesta: si algo falla, se devuelve un mensaje de
    fallback genérico en lugar de propagar el error sin texto visible.
    """
    if state.get("intent") == "fuera_de_dominio":
        logger.info("Consulta fuera de dominio: respuesta fija, sin LLM")
        return {
            "final_response": OUT_OF_DOMAIN_RESPONSE,
            "draft_notifications": [],
            "messages": [AIMessage(content=OUT_OF_DOMAIN_RESPONSE)],
        }

    reason = unavailable_reason()
    if reason and not any(
        [
            state.get("analytics_result"),
            state.get("delay_prediction"),
            state.get("disruption_proposal"),
            state.get("error"),
        ]
    ):
        final_text = f"Sistema en modo degradado: el LLM no está disponible. {reason}"
        return {
            "final_response": final_text,
            "draft_notifications": [],
            "messages": [AIMessage(content=final_text)],
        }

    final_text: str | None = None
    draft_notifications: list[dict] = []

    start = time.perf_counter()
    try:
        result, tokens = invoke_structured(get_llm(), CommunicationOutput, [
            SystemMessage(content=COMMUNICATION_SYSTEM_PROMPT),
            HumanMessage(content=_build_context_block(state)),
        ])

        if not isinstance(result, CommunicationOutput):
            model_dump_fn = getattr(result, "model_dump", None)
            result = model_dump_fn() if callable(model_dump_fn) else dict(result)
            result = CommunicationOutput.model_validate(result)

        final_text = result.final_response
        draft_notifications = [draft.model_dump() for draft in result.draft_notifications]

        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info("Llamada LLM (with_structured_output) -> OK en %.0f ms%s", elapsed_ms, tokens)

    except Exception as exc:  # noqa: BLE001
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.error("Llamada LLM (with_structured_output) -> ERROR tras %.0f ms: %s", elapsed_ms, exc)
        final_text = (
            "No se ha podido generar una respuesta completa debido a un "
            "problema interno. Por favor, reformula tu consulta o inténtalo "
            "de nuevo en unos momentos."
        )
        draft_notifications = []

    if not (final_text or "").strip():
        logger.warning("El LLM devolvio final_response vacio; se usa el texto de respaldo.")
        final_text = EMPTY_RESPONSE_FALLBACK

    return {
        "final_response": final_text,
        "draft_notifications": draft_notifications,
        "messages": [AIMessage(content=final_text)],
    }
