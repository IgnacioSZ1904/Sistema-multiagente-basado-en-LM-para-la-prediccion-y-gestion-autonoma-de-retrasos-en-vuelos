"""
src/sgida/evaluation/runner.py
==============================
Ejecuta el eval set contra un modelo (evolutivo B10-evaluacion-llm).

Etapas:
  - `extraction`: solo el agente analítico (`analytical_agent`), que es
    quien extrae el vuelo y decide la disrupción. Gasta unos 3.500 tokens
    por consulta con Groq.
  - `full`: el grafo completo (`stream_query`, el mismo que usa la API),
    solo con los casos marcados `"full": true`.
  - `intent`: solo el clasificador de intención del supervisor (B11), con
    todos los casos. Es una llamada LLM por consulta (la más barata), y
    puntúa la intención y el vuelo que extrae.

Cada resultado se añade a `evals/runs/<modelo>_<etapa>.jsonl` en cuanto
termina, así que si se corta (cuota de Groq agotada, PC apagado) basta
con relanzar el mismo comando: se salta lo que ya está hecho.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Callable, Iterable

from langchain_core.callbacks import BaseCallbackHandler

from sgida.evaluation.dataset import EVALS_DIR

RUNS_DIR = EVALS_DIR / "runs"
STAGES = ("extraction", "full", "intent")

# Límite gratuito de Groq por minuto (tokens). Se deja un 10 % de margen.
GROQ_TPM = 8000
_RATE_LIMIT_RE = re.compile(r"429|rate.?limit|too many requests", re.IGNORECASE)
_DAILY_LIMIT_RE = re.compile(r"per day|\bTPD\b|\bRPD\b", re.IGNORECASE)
_MAX_RATE_LIMIT_RETRIES = 3


class TokenCounter(BaseCallbackHandler):
    """Suma los tokens de entrada y salida de todas las llamadas al LLM."""

    def __init__(self) -> None:
        self.tokens_in = 0
        self.tokens_out = 0

    def reset(self) -> None:
        self.tokens_in = self.tokens_out = 0

    def on_llm_end(self, response: Any, **kwargs: Any) -> None:
        for generations in getattr(response, "generations", []) or []:
            for generation in generations:
                usage = getattr(getattr(generation, "message", None), "usage_metadata", None) or {}
                self.tokens_in += int(usage.get("input_tokens") or 0)
                self.tokens_out += int(usage.get("output_tokens") or 0)


def run_path(model: str, stage: str, runs_dir: Path = RUNS_DIR, tag: str | None = None) -> Path:
    """
    Fichero de resultados de un modelo y una etapa (nombre válido en Windows).

    Con `tag` (p. ej. "b15") el nombre es `<modelo>@<tag>_<etapa>.jsonl`, para
    no pisar los runs de otra versión del código (evolutivo B15).
    """
    safe = re.sub(r"[^\w.-]+", "-", model)
    if tag:
        safe += "@" + re.sub(r"[^\w.-]+", "-", tag)
    return runs_dir / f"{safe}_{stage}.jsonl"


def load_records(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def configure_llm(provider: str, model: str, counter: TokenCounter) -> None:
    """Fija proveedor, modelo y temperature 0, y engancha el contador de tokens."""
    from sgida.config import llm
    from sgida.config.settings import Settings

    Settings.LLM_PROVIDER = provider
    if provider == "groq":
        Settings.GROQ_MODEL = model
    else:
        Settings.OLLAMA_MODEL = model
    Settings.LLM_TEMPERATURE = 0.0  # resultados más reproducibles
    llm.get_llm.cache_clear()
    llm.get_tool_llm.cache_clear()
    for factory in (llm.get_llm, llm.get_tool_llm):
        factory().callbacks = [counter]


def _is_degraded(messages: Iterable[Any]) -> bool:
    return any("modo degradado" in str(getattr(m, "content", "")) for m in messages or [])


def _evidence(state: dict[str, Any]) -> dict[str, Any]:
    keys = ("analytics_result", "delay_prediction", "disruption_proposal", "flight_context")
    return {k: state.get(k) for k in keys if state.get(k) is not None}


def run_extraction(query: str) -> dict[str, Any]:
    """Solo el agente analítico, con el estado inicial de una consulta nueva."""
    from sgida.agents.analytical_agent import analytical_agent
    from sgida.graph.state import initial_state

    update = analytical_agent(initial_state(query))
    return {
        "path": ["analytical_agent"],
        "final_response": "",
        "state": update,
        "degraded": _is_degraded(update.get("messages")),
    }


def run_intent(query: str) -> dict[str, Any]:
    """Solo el clasificador de intención (B11). Los errores se propagan para ver los límites de Groq."""
    from sgida.agents.intent_classifier import classify_intent

    result = classify_intent(query, raise_errors=True)
    state = ({"intent": result.intent, "flight_context": result.flight_context, "chained": result.chained}
             if result else {})
    return {"path": ["supervisor"], "final_response": "", "state": state, "degraded": False}


def run_full(query: str) -> dict[str, Any]:
    """El grafo completo, registrando la ruta de nodos."""
    from sgida.graph.supervisor import stream_query

    path: list[str] = []
    final: dict[str, Any] = {}
    for kind, node, data in stream_query(query):
        if kind == "final":
            final = data
        else:
            path.append(node)
    return {
        "path": path,
        "final_response": final.get("final_response") or "",
        "state": final,
        "degraded": _is_degraded(final.get("messages")),
    }


def execute_case(case: dict[str, Any], stage: str, counter: TokenCounter,
                 executor: Callable[[str], dict[str, Any]] | None = None) -> dict[str, Any]:
    """Ejecuta un caso y devuelve su registro (nunca lanza: los fallos quedan en `error`)."""
    executor = executor or {"full": run_full, "intent": run_intent}.get(stage, run_extraction)
    counter.reset()
    start = time.perf_counter()
    error = None
    try:
        out = executor(case["query"])
    except Exception as exc:  # noqa: BLE001 — se registra y se sigue con el siguiente caso
        out = {"path": [], "final_response": "", "state": {}, "degraded": False}
        error = f"{type(exc).__name__}: {exc}"[:300]
    state = out["state"]
    error = error or state.get("error")
    prediction = state.get("delay_prediction") or {}
    return {
        "id": case["id"],
        "stage": stage,
        "intent": state.get("intent"),
        "chained": state.get("chained"),
        "flight_context": state.get("flight_context"),
        "is_disruption": prediction.get("is_disruption") if prediction else None,
        "path": out["path"],
        "final_response": out["final_response"],
        "evidence": _evidence(state),
        "error": str(error) if error else None,
        "degraded": out["degraded"],
        "latency_s": round(time.perf_counter() - start, 2),
        "tokens_in": counter.tokens_in,
        "tokens_out": counter.tokens_out,
    }


def pause_for_rate_limit(tokens: int, elapsed_s: float, tpm: int = GROQ_TPM) -> float:
    """
    Segundos a esperar tras una consulta para no superar `tpm` tokens por
    minuto (con un 10 % de margen): si gastó la mitad del límite, se espera
    hasta completar medio minuto desde que empezó.
    """
    needed = tokens / (tpm * 0.9) * 60
    return max(0.0, round(needed - elapsed_s, 1))


def select_cases(cases: list[dict[str, Any]], stage: str) -> list[dict[str, Any]]:
    """Casos de una etapa: `full` solo los marcados `"full": true`; el resto, todos."""
    return [c for c in cases if stage != "full" or c.get("full")]


def run_stage(
    cases: list[dict[str, Any]],
    *,
    model: str,
    provider: str,
    stage: str,
    out_path: Path,
    limit: int | None = None,
    executor: Callable[[str], dict[str, Any]] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = print,
    configure: bool = True,
) -> list[dict[str, Any]]:
    """
    Ejecuta la etapa sobre los casos pendientes y devuelve TODOS los
    registros del fichero (los anteriores más los nuevos).
    """
    if stage not in STAGES:
        raise ValueError(f"Etapa desconocida: {stage}")
    selected = select_cases(cases, stage)
    done = {r["id"] for r in load_records(out_path)}
    pending = [c for c in selected if c["id"] not in done]
    if limit is not None:
        pending = pending[:limit]
    log(f"{model} · {stage}: {len(done)} hechas, {len(pending)} pendientes de {len(selected)}")

    counter = TokenCounter()
    if configure:
        configure_llm(provider, model, counter)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    for i, case in enumerate(pending, 1):
        for attempt in range(_MAX_RATE_LIMIT_RETRIES + 1):
            record = execute_case(case, stage, counter, executor)
            if record["error"] and _DAILY_LIMIT_RE.search(record["error"]):
                # Cuota diaria agotada: no se guarda el caso, se relanza otro día.
                log(f"  {case['id']}: cuota diaria de Groq agotada; relanza el comando mañana.")
                return load_records(out_path)
            limited = record["error"] and _RATE_LIMIT_RE.search(record["error"])
            if not limited or attempt == _MAX_RATE_LIMIT_RETRIES:
                break
            log(f"  {case['id']}: límite de Groq, espero 60 s y reintento")
            sleep(60)
        with out_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        status = "ERROR" if record["error"] else "ok"
        log(f"  [{i}/{len(pending)}] {case['id']} {status} · {record['latency_s']} s · "
            f"{record['tokens_in']}+{record['tokens_out']} tokens")
        if provider == "groq" and i < len(pending):
            wait = pause_for_rate_limit(record["tokens_in"] + record["tokens_out"], record["latency_s"])
            if wait:
                sleep(wait)

    return load_records(out_path)
