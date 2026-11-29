"""
src/sgida/api/services/query_service.py
=======================================
Ejecución de consultas en segundo plano con progreso
(evolutivo B6-streaming-historial).

Cada consulta se ejecuta en su propio hilo (`QueryRun`):
  1. Guarda el mensaje del usuario y un mensaje de respuesta vacío en
     estado 'running' (`conversation_store`).
  2. Recorre el grafo con `stream_query()`. Por cada paso actualiza el
     progreso en SQLite y deja un evento en una cola.
  3. Al terminar guarda el resultado (o el error) y cierra la cola.

Quien quiera seguir la consulta lee la cola: el endpoint SSE la
reenvía al navegador y `execute()` (el `POST /api/query` de siempre)
solo espera al final. Si nadie lee la cola (el usuario cerró la
pestaña), el hilo sigue igual y el resultado queda guardado.

¿Por qué un hilo y no `BackgroundTasks` de FastAPI? `BackgroundTasks`
se ejecuta cuando la respuesta HTTP ya ha terminado, y aquí la
respuesta (el stream) tiene que ir leyendo la consulta mientras se
ejecuta. Y el grafo es código síncrono (llamadas bloqueantes a
Ollama), así que un hilo es la forma natural de ejecutarlo aparte.
"""

from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sgida.api.schemas import QueryResponse
from sgida.api.services import conversation_store
from sgida.config.logging_config import get_logger
from sgida.graph.router import END_NODE
from sgida.graph.supervisor import stream_query

logger = get_logger("api.query_service")

# Texto que ve el usuario si la consulta falla. El detalle técnico va al
# log del backend, no al navegador.
GENERIC_ERROR = "Error interno al procesar la consulta. Revisa los logs del backend."

AGENT_LABELS = {
    "analytical_agent": "Agente analítico",
    "disruption_agent": "Agente de disrupciones",
    "communication_agent": "Agente de comunicación",
}


class ConversationNotFoundError(LookupError):
    """Se pidió continuar una conversación que no existe."""


class QueryFailedError(RuntimeError):
    """La ejecución del grafo terminó con una excepción."""


@dataclass
class QueryRun:
    """Una consulta en ejecución: sus ids y la cola de eventos."""

    conversation_id: str
    message_id: int
    # Elementos: (tipo_evento, datos) o None cuando ya no habrá más.
    events: queue.Queue = field(default_factory=queue.Queue)
    done: threading.Event = field(default_factory=threading.Event)


def summarize(agent: str, changes: dict[str, Any]) -> str:
    """Resumen de una línea de lo que ha producido un agente, para el chat."""
    if changes.get("error"):
        return "Terminó con un aviso de error."
    if agent == "analytical_agent":
        prediction = changes.get("delay_prediction")
        if prediction:
            minutes = round(prediction.get("expected_arr_delay_min", 0))
            verdict = "disrupción" if prediction.get("is_disruption") else "sin disrupción"
            return f"Predicción: {minutes} min de retraso en llegada ({verdict})."
        return "Análisis histórico completado."
    if agent == "disruption_agent":
        proposal = changes.get("disruption_proposal") or {}
        return (
            f"Propuesta de severidad {proposal.get('severity', '?')}, "
            f"~{proposal.get('affected_passengers_est', 0)} pasajeros afectados."
        )
    if agent == "communication_agent":
        drafts = len(changes.get("draft_notifications") or [])
        return f"Respuesta redactada, {drafts} borrador(es) de notificación."
    return "Completado."


def _build_response(state: dict[str, Any], optimization_criterion: str | None) -> dict[str, Any]:
    """Resultado que se guarda y se envía: QueryResponse + flight_context (para el panel)."""
    response = QueryResponse(
        final_response=state.get("final_response") or "",
        next_agent=state.get("next_agent", "END"),
        iteration=state.get("iteration", 0),
        analytics_result=state.get("analytics_result"),
        delay_prediction=state.get("delay_prediction"),
        disruption_proposal=state.get("disruption_proposal"),
        draft_notifications=state.get("draft_notifications"),
        error=state.get("error"),
    ).model_dump(exclude={"conversation_id", "message_id", "drafts"})  # se añaden al enviar
    response["flight_context"] = state.get("flight_context")
    response["optimization_criterion"] = (
        state.get("optimization_criterion") or optimization_criterion or ""
    )
    return response


class QueryService:
    def start(
        self,
        query: str,
        optimization_criterion: str | None = None,
        conversation_id: str | None = None,
    ) -> QueryRun:
        """Guarda la consulta, lanza su hilo y devuelve enseguida."""
        if conversation_id is None:
            conversation_id = conversation_store.create_conversation(query)
        elif not conversation_store.conversation_exists(conversation_id):
            raise ConversationNotFoundError(conversation_id)

        conversation_store.add_user_message(conversation_id, query)
        message_id = conversation_store.create_assistant_message(
            conversation_id, query, optimization_criterion
        )
        run = QueryRun(conversation_id=conversation_id, message_id=message_id)

        # daemon=True: si se para el backend, el hilo no lo retiene. Ese
        # mensaje se queda 'running' y al volver a arrancar pasa a
        # 'interrupted' (conversation_store.mark_interrupted_running).
        threading.Thread(
            target=self._run,
            args=(run, query, optimization_criterion),
            name=f"sgida-query-{message_id}",
            daemon=True,
        ).start()
        return run

    def execute(
        self,
        query: str,
        optimization_criterion: str | None = None,
        conversation_id: str | None = None,
    ) -> QueryResponse:
        """Versión sin streaming (`POST /api/query`): espera al final."""
        run = self.start(query, optimization_criterion, conversation_id)
        run.done.wait()

        conversation = conversation_store.get_conversation(run.conversation_id) or {}
        message = next(m for m in conversation["messages"] if m["id"] == run.message_id)
        if message["status"] != "done":
            raise QueryFailedError(message["error"] or GENERIC_ERROR)
        return QueryResponse(
            **message["result"],
            conversation_id=run.conversation_id,
            message_id=run.message_id,
            drafts=message["drafts"],
        )

    def _run(self, run: QueryRun, query: str, optimization_criterion: str | None) -> None:
        steps: list[dict[str, Any]] = []
        started: dict[str, float] = {}

        def emit(event: str, data: dict[str, Any]) -> None:
            run.events.put((event, data))

        try:
            final_state: dict[str, Any] = {}
            for kind, node, data in stream_query(query, optimization_criterion):
                if kind == "final":
                    final_state = data
                elif node == "supervisor":
                    # El supervisor decide el siguiente agente: ese agente empieza ahora.
                    next_agent = data.get("next_agent")
                    if next_agent and next_agent != END_NODE:
                        started[next_agent] = time.perf_counter()
                        steps.append({
                            "agent": next_agent,
                            "label": AGENT_LABELS.get(next_agent, next_agent),
                            "status": "running",
                            "started_at": datetime.now().isoformat(timespec="seconds"),
                        })
                        conversation_store.update_progress(run.message_id, steps)
                        emit("agent_start", steps[-1])
                else:
                    elapsed_ms = round((time.perf_counter() - started.get(node, time.perf_counter())) * 1000)
                    step = next((s for s in reversed(steps) if s["agent"] == node), None)
                    if step is None:  # no debería pasar: todo agente lo elige antes el supervisor
                        step = {"agent": node, "label": AGENT_LABELS.get(node, node)}
                        steps.append(step)
                    step.update(status="done", summary=summarize(node, data), elapsed_ms=elapsed_ms)
                    conversation_store.update_progress(run.message_id, steps)
                    emit("agent_end", step)

            result = _build_response(final_state, optimization_criterion)
            drafts = conversation_store.finish_message(run.message_id, result)
            emit("final", {
                **result,
                "conversation_id": run.conversation_id,
                "message_id": run.message_id,
                "drafts": drafts,
            })
        except Exception:
            logger.exception("La consulta del mensaje %s ha fallado", run.message_id)
            conversation_store.fail_message(run.message_id, GENERIC_ERROR)
            emit("error", {"message": GENERIC_ERROR, "message_id": run.message_id})
        finally:
            run.done.set()
            run.events.put(None)
