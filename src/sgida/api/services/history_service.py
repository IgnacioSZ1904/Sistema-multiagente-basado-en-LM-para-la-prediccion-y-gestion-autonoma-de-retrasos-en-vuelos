"""
src/sgida/api/services/history_service.py
=========================================
Actividad reciente y métricas globales para el panel de estado del
frontend (vuelos en riesgo, decisiones de los agentes, métricas).

Desde el evolutivo B6-streaming-historial no guarda nada propio: lee
las respuestas terminadas de `conversation_store` (SQLite), que es la
única fuente de verdad. Así el panel sobrevive a un reinicio del
backend y las métricas cuentan todo el historial, no solo las últimas
50 consultas que guardaba antes la lista en memoria.

La forma de la salida no cambia, así que `GET /api/dashboard` y el
frontend siguen igual. Una respuesta «procesada» es un mensaje del
asistente en estado 'done' o 'error' (no cuenta 'running' ni
'interrupted').
"""

from __future__ import annotations

import json
from typing import Any

from sgida.api.services.conversation_store import connect


def get_recent_activity(limit: int = 20) -> list[dict[str, Any]]:
    """Devuelve la actividad más reciente primero, como máximo `limit` entradas."""
    with connect() as con:
        rows = con.execute(
            "SELECT query, optimization_criterion, result, error, finished_at FROM messages "
            "WHERE role = 'assistant' AND status IN ('done', 'error') "
            "ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()

    activity = []
    for row in rows:
        result = json.loads(row["result"]) if row["result"] else {}
        activity.append({
            "timestamp": row["finished_at"],
            "query": row["query"],
            "optimization_criterion": row["optimization_criterion"] or "",
            "flight_context": result.get("flight_context"),
            "delay_prediction": result.get("delay_prediction"),
            "disruption_proposal": result.get("disruption_proposal"),
            "error": row["error"],
        })
    return activity


def get_metrics() -> dict[str, Any]:
    """
    Métricas globales: nº de consultas procesadas, nº de disrupciones
    detectadas y distribución de severidades de las propuestas.

    `json_extract` lee un campo dentro del JSON guardado en `result`
    (un `true` de JSON se lee como 1; un `null`, como NULL).
    """
    with connect() as con:
        total_queries, total_disruptions = con.execute(
            "SELECT COUNT(*), "
            "COALESCE(SUM(json_extract(result, '$.delay_prediction.is_disruption') = 1), 0) "
            "FROM messages WHERE role = 'assistant' AND status IN ('done', 'error')"
        ).fetchone()
        severities = con.execute(
            "SELECT COALESCE(json_extract(result, '$.disruption_proposal.severity'), 'unknown') "
            "AS severity, COUNT(*) AS n FROM messages "
            "WHERE role = 'assistant' AND status IN ('done', 'error') "
            "AND json_extract(result, '$.disruption_proposal') IS NOT NULL "
            "GROUP BY severity ORDER BY severity"
        ).fetchall()

    return {
        "total_queries": total_queries,
        "total_disruptions": total_disruptions,
        "severity_distribution": {row["severity"]: row["n"] for row in severities},
    }
