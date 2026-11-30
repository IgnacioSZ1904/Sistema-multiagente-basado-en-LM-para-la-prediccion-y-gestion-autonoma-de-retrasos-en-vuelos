"""Cálculo de métricas del benchmark de Ollama (evolutivo B14-qwen-local-cpu)."""

from types import SimpleNamespace

from sgida.evaluation.llm_benchmark import (
    OllamaMetricsHandler,
    QueryResult,
    call_metrics,
    markdown_table,
    summarize,
)

# Respuesta típica de Ollama: duraciones en nanosegundos.
METADATA = {
    "load_duration": 2_000_000_000,
    "total_duration": 12_000_000_000,
    "prompt_eval_count": 1000,
    "prompt_eval_duration": 4_000_000_000,
    "eval_count": 100,
    "eval_duration": 10_000_000_000,
}


def test_call_metrics_converts_nanoseconds_and_rates():
    metrics = call_metrics(METADATA)
    assert metrics["load_s"] == 2.0
    assert metrics["prompt_tok_s"] == 250.0
    assert metrics["output_tok_s"] == 10.0


def test_call_metrics_tolerates_missing_fields():
    assert call_metrics({})["output_tok_s"] == 0.0


def test_handler_records_only_ollama_responses():
    handler = OllamaMetricsHandler()
    ollama = SimpleNamespace(message=SimpleNamespace(response_metadata=METADATA))
    other = SimpleNamespace(message=SimpleNamespace(response_metadata={"model": "x"}))
    handler.on_llm_end(SimpleNamespace(generations=[[ollama, other]]))
    assert len(handler.calls) == 1


def test_summarize_weights_rates_by_tokens_and_finds_slowest_agent():
    fast = call_metrics(METADATA)
    slow = call_metrics({**METADATA, "total_duration": 60_000_000_000, "eval_count": 300,
                         "eval_duration": 60_000_000_000})
    result = QueryResult("qwen3:4b", "disrupcion", 75.0, True,
                         {"analytical_agent": [fast], "communication_agent": [slow]})

    row = summarize(result)

    assert row["llm_calls"] == 2
    assert row["output_tokens"] == 400
    assert row["output_tok_s"] == round(400 / 70, 1)  # 10 s + 60 s generando
    assert row["slowest_agent"] == "communication_agent"
    assert "| qwen3:4b | disrupcion | ✅ |" in markdown_table([row])
