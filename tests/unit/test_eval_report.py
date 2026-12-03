"""Informe del eval set (evolutivo B10-evaluacion-llm)."""

import json

from sgida.evaluation.report import MARKER, build_report, write_report

FC = {"origin": "Orlando, FL", "destination": "Newark, NJ", "airline": "B6",
      "month": 7, "scheduled_dep": 2000}
CASES = [{"id": "vc-01", "block": "vuelo_completo", "query": "q",
          "expected": {"flight_specific": True, "flight_context": FC}}]


def _write_run(runs_dir, name, records):
    runs_dir.mkdir(exist_ok=True)
    (runs_dir / name).write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")


def _record(month=7):
    return {"id": "vc-01", "stage": "extraction", "flight_context": {**FC, "month": month},
            "is_disruption": True, "path": ["analytical_agent"], "final_response": "", "evidence": {},
            "error": None, "degraded": False, "latency_s": 4.0, "tokens_in": 3000, "tokens_out": 90}


def test_report_has_one_row_per_run_and_lists_failures(tmp_path):
    runs = tmp_path / "runs"
    _write_run(runs, "openai-gpt-oss-120b_extraction.jsonl", [_record()])
    _write_run(runs, "qwen3-1.7b_extraction.jsonl", [_record(month=6)])
    report = build_report(CASES, {"vc-01": True}, runs)
    assert "| openai-gpt-oss-120b | extraction | 1 | 100 %" in report
    assert "| qwen3-1.7b | extraction | 1 | 0 %" in report
    assert "**qwen3-1.7b · extraction:** `vc-01` (extraction_exact)" in report
    assert "**openai-gpt-oss-120b · extraction:** ninguno" in report


def test_report_without_runs(tmp_path):
    assert "Todavía no hay resultados" in build_report(CASES, {}, tmp_path)


def test_write_report_keeps_conclusions(tmp_path):
    path = tmp_path / "evaluacion.md"
    write_report("# Tabla v1\n", path)
    text = path.read_text(encoding="utf-8").replace("_Pendiente._", "El 120b gana.")
    path.write_text(text, encoding="utf-8")
    write_report("# Tabla v2\n", path)
    final = path.read_text(encoding="utf-8")
    assert "# Tabla v2" in final and "El 120b gana." in final and "Tabla v1" not in final
    assert final.count(MARKER) == 1


def test_report_separa_runs_con_tag_y_muestra_bloque_formatos(tmp_path):
    runs = tmp_path / "runs"
    cases = CASES + [{"id": "fo-01", "block": "formatos", "query": "q",
                      "expected": {"flight_specific": True, "flight_context": FC}}]
    _write_run(runs, "qwen3-1.7b_extraction.jsonl", [_record(month=6)])
    _write_run(runs, "qwen3-1.7b@b15_extraction.jsonl", [_record()])
    _write_run(runs, "qwen3-1.7b@b15-formatos_extraction.jsonl", [{**_record(), "id": "fo-01"}])
    report = build_report(cases, {}, runs)
    assert "| qwen3-1.7b | extraction | 1 | 0 %" in report
    assert "| qwen3-1.7b@b15 | extraction | 1 | 100 %" in report
    assert "| formatos |" in report
    assert "| qwen3-1.7b@b15-formatos | extraction |" in report


def test_report_muestra_columna_intencion(tmp_path):
    # B11: los runs con intención la puntúan; los de B10 muestran «—».
    runs = tmp_path / "runs"
    _write_run(runs, "m@b11_intent.jsonl", [{**_record(), "stage": "intent", "intent": "general",
                                            "is_disruption": None, "path": ["supervisor"]}])
    _write_run(runs, "m_extraction.jsonl", [_record()])
    report = build_report(CASES, {"vc-01": True}, runs)
    assert "Intención" in report
    assert "**m@b11 · intent:** `vc-01` (intent_ok)" in report
