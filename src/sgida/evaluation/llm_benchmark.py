"""
src/sgida/evaluation/llm_benchmark.py
=====================================
Benchmark de modelos locales de Ollama (evolutivo B14-qwen-local-cpu).

Para cada modelo ejecuta consultas COMPLETAS del sistema (el mismo grafo
que usa la API) y mide cada llamada al LLM con los tiempos que devuelve
Ollama en la respuesta:

  - `load_duration`: cargar el modelo en memoria (solo si no estaba).
  - `prompt_eval_count/duration`: leer el prompt (rápido).
  - `eval_count/duration`: generar la respuesta (lento en CPU).

Las duraciones vienen en nanosegundos. Se ejecuta desde
`scripts/benchmark_llm.py` en el PC con Ollama; nunca en CI.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler

NS = 1e9

# Consultas del benchmark: una con disrupción (pasa por los 3 agentes) y
# una general (solo analítico + comunicación).
DEFAULT_QUERIES = {
    "disrupcion": (
        "¿Se va a retrasar el vuelo de JetBlue (B6) de Orlando, FL a Newark, NJ "
        "del 2 de julio de 2023 con salida a las 20:00?"
    ),
    "general": "¿Qué aeropuertos tienen más retrasos?",
}


def call_metrics(response_metadata: dict[str, Any]) -> dict[str, float]:
    """Métricas de UNA llamada a partir del `response_metadata` de Ollama."""
    def seconds(key: str) -> float:
        return (response_metadata.get(key) or 0) / NS

    prompt_tokens = response_metadata.get("prompt_eval_count") or 0
    output_tokens = response_metadata.get("eval_count") or 0
    prompt_s, output_s = seconds("prompt_eval_duration"), seconds("eval_duration")
    return {
        "load_s": seconds("load_duration"),
        "total_s": seconds("total_duration"),
        "prompt_tokens": prompt_tokens,
        "output_tokens": output_tokens,
        "prompt_tok_s": prompt_tokens / prompt_s if prompt_s else 0.0,
        "output_tok_s": output_tokens / output_s if output_s else 0.0,
    }


class OllamaMetricsHandler(BaseCallbackHandler):
    """Callback de LangChain que guarda las métricas de cada llamada al LLM."""

    def __init__(self) -> None:
        self.calls: list[dict[str, float]] = []

    def on_llm_end(self, response: Any, **kwargs: Any) -> None:
        for generations in response.generations:
            for generation in generations:
                message = getattr(generation, "message", None)
                metadata = getattr(message, "response_metadata", None) or {}
                if "eval_count" in metadata:
                    self.calls.append(call_metrics(metadata))


@dataclass
class QueryResult:
    model: str
    query: str
    wall_s: float
    ok: bool
    calls_by_agent: dict[str, list[dict[str, float]]] = field(default_factory=dict)
    note: str = ""

    @property
    def calls(self) -> list[dict[str, float]]:
        return [call for calls in self.calls_by_agent.values() for call in calls]


def summarize(result: QueryResult) -> dict[str, Any]:
    """Una fila de la tabla: totales y velocidades medias ponderadas por tokens."""
    calls = result.calls
    prompt_tokens = sum(c["prompt_tokens"] for c in calls)
    output_tokens = sum(c["output_tokens"] for c in calls)
    prompt_s = sum(c["prompt_tokens"] / c["prompt_tok_s"] for c in calls if c["prompt_tok_s"])
    output_s = sum(c["output_tokens"] / c["output_tok_s"] for c in calls if c["output_tok_s"])
    return {
        "model": result.model,
        "query": result.query,
        "ok": result.ok,
        "wall_s": round(result.wall_s, 1),
        "llm_calls": len(calls),
        "prompt_tokens": prompt_tokens,
        "output_tokens": output_tokens,
        "prompt_tok_s": round(prompt_tokens / prompt_s, 1) if prompt_s else 0.0,
        "output_tok_s": round(output_tokens / output_s, 1) if output_s else 0.0,
        "slowest_agent": max(
            result.calls_by_agent,
            key=lambda agent: sum(c["total_s"] for c in result.calls_by_agent[agent]),
            default="",
        ),
        "note": result.note,
    }


def markdown_table(rows: list[dict[str, Any]]) -> str:
    header = (
        "| Modelo | Consulta | OK | Tiempo total (s) | Llamadas LLM | Tokens prompt | "
        "Tokens salida | Lectura (tok/s) | Generación (tok/s) | Agente más lento | Nota |\n"
        "|---|---|---|---|---|---|---|---|---|---|---|\n"
    )
    lines = [
        f"| {r['model']} | {r['query']} | {'✅' if r['ok'] else '❌'} | {r['wall_s']} | {r['llm_calls']} | "
        f"{r['prompt_tokens']} | {r['output_tokens']} | {r['prompt_tok_s']} | {r['output_tok_s']} | "
        f"{r['slowest_agent']} | {r['note']} |"
        for r in rows
    ]
    return header + "\n".join(lines) + "\n"


def run_query_measured(model: str, name: str, query: str) -> QueryResult:
    """
    Ejecuta una consulta completa con Ollama y `model`, atribuyendo cada
    llamada al agente (nodo del grafo) que la hizo.
    """
    from sgida.config import llm
    from sgida.config.settings import Settings
    from sgida.graph.supervisor import stream_query

    Settings.LLM_PROVIDER = "ollama"
    Settings.OLLAMA_MODEL = model
    llm.get_llm.cache_clear()
    llm.get_tool_llm.cache_clear()
    handler = OllamaMetricsHandler()
    for factory in (llm.get_llm, llm.get_tool_llm):
        factory().callbacks = [handler]

    by_agent: dict[str, list[dict[str, float]]] = {}
    seen = 0
    final: dict[str, Any] = {}
    note = ""
    start = time.perf_counter()
    try:
        for kind, node, data in stream_query(query):
            if kind == "final":
                final = data
                continue
            new_calls = handler.calls[seen:]
            seen = len(handler.calls)
            if new_calls:
                by_agent.setdefault(node, []).extend(new_calls)
    except Exception as exc:  # el benchmark sigue con el siguiente modelo
        note = f"excepción: {type(exc).__name__}"
    wall = time.perf_counter() - start

    ok = bool(final.get("final_response")) and not final.get("error") and not note
    if final.get("error") and not note:
        note = str(final["error"])[:80]
    return QueryResult(model, name, wall, ok, by_agent, note)


def warm_up(model: str) -> float:
    """Carga el modelo en memoria con una llamada mínima; devuelve los segundos de carga."""
    from sgida.config import llm
    from sgida.config.settings import Settings

    Settings.LLM_PROVIDER = "ollama"
    Settings.OLLAMA_MODEL = model
    llm.get_llm.cache_clear()
    response = llm.get_llm().invoke("Responde solo: ok")
    return call_metrics(getattr(response, "response_metadata", {}) or {})["load_s"]
