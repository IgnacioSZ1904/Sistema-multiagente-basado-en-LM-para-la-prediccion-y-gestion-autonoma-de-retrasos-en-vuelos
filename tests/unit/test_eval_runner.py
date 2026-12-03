"""Runner del eval set con el LLM simulado (evolutivo B10-evaluacion-llm)."""

from types import SimpleNamespace

from sgida.evaluation.runner import (
    TokenCounter,
    load_records,
    pause_for_rate_limit,
    run_path,
    run_stage,
    select_cases,
)

CASES = [
    {"id": "a", "block": "general", "query": "qa", "full": True, "expected": {}},
    {"id": "b", "block": "general", "query": "qb", "full": False, "expected": {}},
    {"id": "c", "block": "general", "query": "qc", "full": True, "expected": {}},
]


def _executor(calls, error=None):
    def run(query):
        calls.append(query)
        return {"path": ["analytical_agent"], "final_response": "ok", "degraded": False,
                "state": {"error": error(query) if error else None,
                          "delay_prediction": {"is_disruption": True},
                          "flight_context": {"origin": "X"}}}
    return run


def _run(tmp_path, stage="extraction", executor=None, provider="ollama", limit=None, sleeps=None):
    return run_stage(
        CASES, model="m", provider=provider, stage=stage, out_path=tmp_path / "r.jsonl",
        limit=limit, executor=executor, sleep=(sleeps.append if sleeps is not None else lambda s: None),
        log=lambda msg: None, configure=False,
    )


def test_extraction_runs_all_and_full_only_marked(tmp_path):
    calls = []
    records = _run(tmp_path, executor=_executor(calls))
    assert calls == ["qa", "qb", "qc"]
    assert records[0]["is_disruption"] is True and records[0]["flight_context"] == {"origin": "X"}

    calls_full = []
    run_stage(CASES, model="m", provider="ollama", stage="full", out_path=tmp_path / "f.jsonl",
              executor=_executor(calls_full), log=lambda m: None, configure=False)
    assert calls_full == ["qa", "qc"]


def test_resume_skips_done_cases(tmp_path):
    calls = []
    _run(tmp_path, executor=_executor(calls), limit=1)
    assert calls == ["qa"]
    records = _run(tmp_path, executor=_executor(calls))
    assert calls == ["qa", "qb", "qc"]
    assert [r["id"] for r in records] == ["a", "b", "c"]


def test_exception_is_recorded_not_raised(tmp_path):
    def boom(query):
        raise RuntimeError("caído")
    records = _run(tmp_path, executor=boom)
    assert all(r["error"].startswith("RuntimeError") for r in records)


def test_rate_limit_retries_after_waiting(tmp_path):
    calls, sleeps = [], []
    first = {"qa": True}

    def error(query):
        if first.pop(query, False):
            return "Error code: 429 rate_limit_exceeded (tokens per minute)"
        return None

    records = _run(tmp_path, executor=_executor(calls, error), limit=1, sleeps=sleeps)
    assert calls == ["qa", "qa"]
    assert 60 in sleeps
    assert records[0]["error"] is None


def test_daily_limit_stops_without_saving(tmp_path):
    calls = []
    records = _run(tmp_path, executor=_executor(calls, lambda q: "429: Limit 200000 tokens per day (TPD)"))
    assert calls == ["qa"] and records == []
    assert load_records(tmp_path / "r.jsonl") == []


def test_pause_for_rate_limit():
    assert pause_for_rate_limit(3600, elapsed_s=10) == 20.0  # 3.600 de 7.200 útiles → 30 s
    assert pause_for_rate_limit(500, elapsed_s=10) == 0.0


def test_token_counter_sums_usage():
    counter = TokenCounter()
    message = SimpleNamespace(usage_metadata={"input_tokens": 10, "output_tokens": 3})
    counter.on_llm_end(SimpleNamespace(generations=[[SimpleNamespace(message=message)]]))
    counter.on_llm_end(SimpleNamespace(generations=[[SimpleNamespace(message=message)]]))
    assert (counter.tokens_in, counter.tokens_out) == (20, 6)


def test_run_path_is_safe_for_windows(tmp_path):
    assert run_path("openai/gpt-oss-20b", "full", tmp_path).name == "openai-gpt-oss-20b_full.jsonl"
    assert run_path("qwen3:1.7b", "extraction", tmp_path).name == "qwen3-1.7b_extraction.jsonl"


def test_run_path_con_tag_no_pisa_el_run_sin_tag(tmp_path):
    from sgida.evaluation.runner import run_path

    base = run_path("qwen3:1.7b", "extraction", tmp_path)
    tagged = run_path("qwen3:1.7b", "extraction", tmp_path, tag="b15-formatos")
    assert base.name == "qwen3-1.7b_extraction.jsonl"
    assert tagged.name == "qwen3-1.7b@b15-formatos_extraction.jsonl"


def test_intent_stage_runs_all_cases_and_saves_intent(tmp_path):
    # B11: la etapa intent usa todos los casos y guarda la intención.
    def classify(query):
        return {"path": ["supervisor"], "final_response": "", "degraded": False,
                "state": {"intent": "general", "flight_context": None}}
    assert [c["id"] for c in select_cases(CASES, "intent")] == ["a", "b", "c"]
    records = _run(tmp_path, stage="intent", executor=classify)
    assert [r["intent"] for r in records] == ["general"] * 3
    assert all(r["stage"] == "intent" for r in records)
