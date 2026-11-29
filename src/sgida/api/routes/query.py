from __future__ import annotations

import json
import queue
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from sgida.api.schemas import QueryRequest, QueryResponse
from sgida.api.services.query_service import (
    ConversationNotFoundError,
    QueryFailedError,
    QueryRun,
    QueryService,
)

router = APIRouter(tags=["query"])
service = QueryService()

# Si en este tiempo no llega ningún evento (un agente puede tardar
# minutos con Ollama en CPU), se envía un `ping` para que ni el
# navegador ni un proxy intermedio den la conexión por muerta.
PING_SECONDS = 15.0


@router.post("/query", response_model=QueryResponse)
def execute_query(payload: QueryRequest) -> QueryResponse:
    """Ejecuta la consulta y devuelve el resultado al terminar (sin progreso)."""
    try:
        return service.execute(payload.query, payload.optimization_criterion, payload.conversation_id)
    except ConversationNotFoundError:
        raise HTTPException(status_code=404, detail="Conversación no encontrada")
    except QueryFailedError as exc:
        raise HTTPException(status_code=500, detail=str(exc))


def _sse(event: str, data: dict[str, Any]) -> str:
    """Un mensaje SSE: líneas `event:` y `data:` y una línea en blanco que lo cierra."""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def _event_stream(run: QueryRun) -> Iterator[str]:
    """
    Reenvía al navegador los eventos de la cola de la consulta.

    Si el navegador se desconecta, Starlette deja de pedir elementos a
    este generador y lo cierra; el hilo de la consulta no se entera y
    termina igualmente (P6-a del análisis).
    """
    yield _sse("start", {"conversation_id": run.conversation_id, "message_id": run.message_id})
    while True:
        try:
            item = run.events.get(timeout=PING_SECONDS)
        except queue.Empty:
            yield _sse("ping", {})
            continue
        if item is None:  # la consulta ha terminado (tras 'final' o 'error')
            return
        event, data = item
        yield _sse(event, data)


@router.post("/query/stream")
def stream_query(payload: QueryRequest) -> StreamingResponse:
    """
    Ejecuta la consulta y emite su progreso con Server-Sent Events:
    `start`, `agent_start`, `agent_end`, `final` o `error`, y `ping`.
    """
    try:
        run = service.start(payload.query, payload.optimization_criterion, payload.conversation_id)
    except ConversationNotFoundError:
        raise HTTPException(status_code=404, detail="Conversación no encontrada")
    return StreamingResponse(
        _event_stream(run),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            # Evita que un proxy (p. ej. nginx) acumule la respuesta antes de enviarla.
            "X-Accel-Buffering": "no",
        },
    )
