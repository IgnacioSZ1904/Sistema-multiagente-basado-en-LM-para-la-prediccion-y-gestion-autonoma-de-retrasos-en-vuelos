"""
src/sgida/evaluation/cli.py
===========================
Comando `sgida-eval` (evolutivo B10-evaluacion-llm). Se ejecuta en el PC
con la base de datos, el modelo ML y la clave de Groq; nunca en CI.

    uv run sgida-eval gold
    uv run sgida-eval run --model openai/gpt-oss-120b --stage extraction
    uv run sgida-eval run --model qwen3:1.7b --provider ollama --stage full
    uv run sgida-eval run --model qwen3:1.7b --provider ollama --stage extraction --tag b15
    uv run sgida-eval run --model qwen3:1.7b --provider ollama --stage extraction --dataset formatos
    uv run sgida-eval run --model openai/gpt-oss-120b --stage intent --tag b11
    uv run sgida-eval report

`--tag` separa los resultados de otra versión del código (fichero
`<modelo>@<tag>_<etapa>.jsonl`); `--dataset formatos` usa
`evals/dataset_formatos.jsonl` y añade "formatos" a la etiqueta (B15).

`run` se puede cortar y relanzar: continúa donde lo dejó. Cuando la etapa
está completa, la registra en MLflow (experimento `sgida-eval`).
"""

from __future__ import annotations

import argparse
import hashlib

from sgida.config.settings import Settings
from sgida.evaluation.dataset import (
    DATASETS,
    FLIGHT_BLOCKS,
    load_all_cases,
    load_gold,
    load_named,
    save_gold,
)
from sgida.evaluation.report import build_report, summary_metrics, write_report
from sgida.evaluation.runner import STAGES, run_path, run_stage, select_cases
from sgida.evaluation.scoring import FLIGHT_FIELDS

EXPERIMENT = "sgida-eval"


def cmd_gold(_: argparse.Namespace) -> None:
    """is_disruption esperado de cada caso, con el modelo ML publicado y el vuelo correcto."""
    from sgida.ml.predictor import DelayPredictor

    predictor = DelayPredictor.load(Settings.DELAY_MODEL_PATH)
    if predictor is None:
        raise SystemExit(f"No hay modelo publicado en {Settings.DELAY_MODEL_PATH}: ejecuta sgida-train antes.")
    gold: dict[str, bool] = {}
    skipped: list[str] = []
    for case in load_all_cases():
        fc = case["expected"].get("flight_context") or {}
        if case["block"] not in FLIGHT_BLOCKS or set(fc) != set(FLIGHT_FIELDS):
            continue  # sin vuelo completo no hay predicción que comparar
        prediction = predictor.predict(fc)
        if prediction is None:
            skipped.append(case["id"])
            continue
        gold[case["id"]] = bool(prediction["is_disruption"])
    save_gold(gold)
    positives = sum(gold.values())
    print(f"Gold guardado: {positives} con disrupción, {len(gold) - positives} sin ella.")
    if skipped:
        print(f"Sin predicción (ruta desconocida para el modelo): {', '.join(skipped)}")


def _run_tag(args: argparse.Namespace) -> str | None:
    """Etiqueta del fichero de resultados: la del usuario más el dataset si no es el principal."""
    parts = [args.tag, None if args.dataset == "main" else args.dataset]
    return "-".join(p for p in parts if p) or None


def _log_to_mlflow(args: argparse.Namespace, cases: list[dict], records: list[dict]) -> None:
    from sgida.pipeline.train import Tracker

    out = run_path(args.model, args.stage, tag=_run_tag(args))
    dataset_path, _ = DATASETS[args.dataset]
    tracker = Tracker(True, Settings.MLFLOW_TRACKING_URI, experiment=EXPERIMENT)
    label = f"{args.model}@{_run_tag(args)}" if _run_tag(args) else args.model
    with tracker.start(f"{label} · {args.stage}"):
        tracker.params({
            "model": args.model,
            "provider": args.provider,
            "stage": args.stage,
            "dataset": args.dataset,
            "tag": _run_tag(args) or "",
            "temperature": 0.0,
            "cases": len(records),
            "dataset_sha256": hashlib.sha256(dataset_path.read_bytes()).hexdigest()[:12],
        })
        tracker.metrics(summary_metrics(cases, load_gold(), records))
        tracker.artifact(out)
        tracker.artifact(dataset_path)
    print(f"Registrado en MLflow (experimento {EXPERIMENT}).")


def cmd_run(args: argparse.Namespace) -> None:
    cases = load_named(args.dataset)
    if not load_gold():
        print("Aviso: no hay gold (evals/gold.json); ejecuta antes `sgida-eval gold`.")
    selected = select_cases(cases, args.stage)
    out_path = run_path(args.model, args.stage, tag=_run_tag(args))
    print(f"Resultados en {out_path}")
    records = run_stage(cases, model=args.model, provider=args.provider, stage=args.stage,
                        out_path=out_path, limit=args.limit)
    if len(records) < len(selected):
        print(f"Etapa incompleta ({len(records)}/{len(selected)}): relanza el mismo comando para seguir.")
        return
    metrics = summary_metrics(cases, load_gold(), records)
    print("Métricas:", {k: v for k, v in metrics.items() if v is not None})
    if not args.no_mlflow:
        _log_to_mlflow(args, cases, records)


def cmd_report(_: argparse.Namespace) -> None:
    from sgida.evaluation.report import REPORT_PATH

    write_report(build_report(load_all_cases(), load_gold()))
    print(f"Informe escrito en {REPORT_PATH}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="sgida-eval", description="Eval set de SGIDA (B10).")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("gold", help="Calcula is_disruption esperado con el modelo ML").set_defaults(func=cmd_gold)

    run = sub.add_parser("run", help="Ejecuta una etapa con un modelo")
    run.add_argument("--model", required=True, help="p. ej. openai/gpt-oss-120b o qwen3:1.7b")
    run.add_argument("--provider", choices=("groq", "ollama"), default="groq")
    run.add_argument("--stage", choices=STAGES, required=True)
    run.add_argument("--limit", type=int, help="Ejecuta como mucho N casos pendientes (para probar)")
    run.add_argument("--no-mlflow", action="store_true", help="No registrar en MLflow")
    run.add_argument("--dataset", choices=tuple(DATASETS), default="main",
                     help="main = evals/dataset.jsonl (B10); formatos = evals/dataset_formatos.jsonl (B15)")
    run.add_argument("--tag", help="Etiqueta del run (p. ej. b15): fichero <modelo>@<tag>_<etapa>.jsonl")
    run.set_defaults(func=cmd_run)

    sub.add_parser("report", help="Genera docs/evaluacion.md").set_defaults(func=cmd_report)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
