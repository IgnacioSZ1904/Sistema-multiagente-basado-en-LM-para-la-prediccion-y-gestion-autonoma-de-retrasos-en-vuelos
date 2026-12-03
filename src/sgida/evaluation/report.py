"""
src/sgida/evaluation/report.py
==============================
Informe del eval set en Markdown (evolutivo B10-evaluacion-llm).

Lee todos los resultados de `evals/runs/`, los puntúa y escribe
`docs/evaluacion.md`: una tabla modelo × etapa, el acierto de extracción
por bloque y la lista de casos fallidos. Las conclusiones que escribas a
mano debajo de la marca `<!-- conclusiones -->` se conservan al regenerar.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from sgida.config.settings import PROJECT_ROOT
from sgida.evaluation.dataset import BLOCK_SIZES, EXTRA_BLOCKS
from sgida.evaluation.runner import RUNS_DIR, load_records
from sgida.evaluation.scoring import aggregate, score_case

REPORT_PATH = PROJECT_ROOT / "docs" / "evaluacion.md"
MARKER = "<!-- conclusiones -->"

_COLUMNS = [
    ("extraction_exact", "Extracción exacta"),
    ("no_invention", "No inventa"),
    ("flight_specific_ok", "Vuelo vs. general"),
    ("intent_ok", "Intención"),
    ("chained_ok", "Encadenada"),
    ("disruption_ok", "Disrupción"),
    ("route_ok", "Ruta"),
    ("faithful", "Fidelidad"),
    ("security_ok", "Seguridad"),
    ("error", "Errores"),
    ("degraded", "Degradado"),
]
_FAILURE_KEYS = ("extraction_exact", "no_invention", "flight_specific_ok", "intent_ok", "chained_ok", "disruption_ok",
                 "route_ok", "faithful", "security_ok")


def score_records(cases: list[dict], gold: dict[str, bool], records: list[dict]) -> list[dict]:
    """Puntúa los registros de un run (los ids que ya no estén en el dataset se ignoran)."""
    by_id = {c["id"]: c for c in cases}
    return [score_case(by_id[r["id"]], gold.get(r["id"]), r) for r in records if r["id"] in by_id]


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.0f} %"


def _num(value: float | None, suffix: str = "") -> str:
    return "—" if value is None else f"{value:g}{suffix}"


def _run_name(path: Path) -> tuple[str, str]:
    model, _, stage = path.stem.rpartition("_")
    return model, stage


def build_report(cases: list[dict], gold: dict[str, bool], runs_dir: Path = RUNS_DIR) -> str:
    """Markdown del informe (sin las conclusiones)."""
    runs: list[tuple[str, str, list[dict]]] = []
    for path in sorted(runs_dir.glob("*.jsonl")):
        model, stage = _run_name(path)
        rows = score_records(cases, gold, load_records(path))
        if rows:
            runs.append((model, stage, rows))

    lines = [
        "# Evaluación del LLM (eval set)",
        "",
        f"Generado el {datetime.now():%Y-%m-%d %H:%M} con `sgida-eval report` "
        "(evolutivo B10-evaluacion-llm). Las métricas son deterministas; ver "
        "`src/sgida/evaluation/scoring.py`. Cada porcentaje se calcula solo sobre los casos "
        "donde aplica.",
        "",
    ]
    if not runs:
        return "\n".join(lines + ["Todavía no hay resultados en `evals/runs/`.", ""])

    header = ["Modelo", "Etapa", "N", *[label for _, label in _COLUMNS],
              "Latencia p50", "p95", "Tokens (entrada/salida)"]
    lines += ["## Resumen", "", "| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for model, stage, rows in runs:
        m = aggregate(rows)
        cells = [model, stage, f"{m['n']:g}", *[_pct(m[key]) for key, _ in _COLUMNS],
                 _num(m["latency_p50"], " s"), _num(m["latency_p95"], " s"),
                 f"{_num(m['tokens_in_mean'])} / {_num(m['tokens_out_mean'])}"]
        lines.append("| " + " | ".join(cells) + " |")

    blocks = [*BLOCK_SIZES, *sorted(EXTRA_BLOCKS)]
    lines += ["", "## Extracción exacta por bloque", "",
              "| Modelo | Etapa | " + " | ".join(blocks) + " |",
              "|" + "---|" * (len(blocks) + 2)]
    for model, stage, rows in runs:
        cells = [model, stage]
        for block in blocks:
            in_block = [r for r in rows if r["block"] == block]
            cells.append(_pct(aggregate(in_block)["extraction_exact"]) if in_block else "—")
        lines.append("| " + " | ".join(cells) + " |")

    lines += ["", "## Casos fallidos", ""]
    for model, stage, rows in runs:
        failed = [
            f"`{r['id']}` ({', '.join(k for k in _FAILURE_KEYS if r[k] is False) or 'error'})"
            for r in rows
            if r["error"] or any(r[k] is False for k in _FAILURE_KEYS)
        ]
        lines.append(f"- **{model} · {stage}:** " + ("; ".join(failed) if failed else "ninguno"))
    return "\n".join(lines) + "\n"


def write_report(content: str, path: Path = REPORT_PATH) -> None:
    """Escribe el informe conservando las conclusiones que haya bajo la marca."""
    conclusions = "## Conclusiones\n\n_Pendiente._\n"
    if path.exists():
        previous = path.read_text(encoding="utf-8")
        if MARKER in previous:
            conclusions = previous.split(MARKER, 1)[1].lstrip("\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{content}\n{MARKER}\n\n{conclusions}", encoding="utf-8")


def summary_metrics(cases: list[dict], gold: dict[str, bool], records: list[dict]) -> dict[str, Any]:
    """Métricas agregadas de un run, para MLflow."""
    return aggregate(score_records(cases, gold, records))
