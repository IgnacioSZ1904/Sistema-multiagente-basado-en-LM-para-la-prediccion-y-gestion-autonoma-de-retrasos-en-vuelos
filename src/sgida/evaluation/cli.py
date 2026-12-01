"""
src/sgida/evaluation/cli.py
===========================
Comando `sgida-eval` (evolutivo B10-evaluacion-llm). Se ejecuta en el PC
con la base de datos, el modelo ML y la clave de Groq; nunca en CI.

    uv run sgida-eval gold
    uv run sgida-eval run --model openai/gpt-oss-120b --stage extraction
    uv run sgida-eval run --model qwen3:1.7b --provider ollama --stage full
    uv run sgida-eval report

`run` se puede cortar y relanzar: continúa donde lo dejó. Cuando la etapa
está completa, la registra en MLflow (experimento `sgida-eval`).
"""

from __future__ import annotations

import argparse
import hashlib

from sgida.config.settings import Settings
from sgida.evaluation.dataset import DATASET_PATH, FLIGHT_BLOCKS, load_dataset, load_gold, save_gold
from sgida.evaluation.report import build_report, summary_metrics, write_report
from sgida.evaluation.runner import STAGES, run_path, run_stage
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
    for case in load_dataset():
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


def _log_to_mlflow(args: argparse.Namespace, cases: list[dict], records: list[dict]) -> None:
    from sgida.pipeline.train import Tracker

    out = run_path(args.model, args.stage)
    tracker = Tracker(True, Settings.MLFLOW_TRACKING_URI, experiment=EXPERIMENT)
    with tracker.start(f"{args.model} · {args.stage}"):
        tracker.params({
            "model": args.model,
            "provider": args.provider,
            "stage": args.stage,
            "temperature": 0.0,
            "cases": len(records),
            "dataset_sha256": hashlib.sha256(DATASET_PATH.read_bytes()).hexdigest()[:12],
        })
        tracker.metrics(summary_metrics(cases, load_gold(), records))
        tracker.artifact(out)
        tracker.artifact(DATASET_PATH)
    print(f"Registrado en MLflow (experimento {EXPERIMENT}).")


def cmd_run(args: argparse.Namespace) -> None:
    cases = load_dataset()
    if not load_gold():
        print("Aviso: no hay gold (evals/gold.json); ejecuta antes `sgida-eval gold`.")
    selected = [c for c in cases if args.stage == "extraction" or c.get("full")]
    records = run_stage(cases, model=args.model, provider=args.provider, stage=args.stage,
                        out_path=run_path(args.model, args.stage), limit=args.limit)
    if len(records) < len(selected):
        print(f"Etapa incompleta ({len(records)}/{len(selected)}): relanza el mismo comando para seguir.")
        return
    metrics = summary_metrics(cases, load_gold(), records)
    print("Métricas:", {k: v for k, v in metrics.items() if v is not None})
    if not args.no_mlflow:
        _log_to_mlflow(args, cases, records)


def cmd_report(_: argparse.Namespace) -> None:
    from sgida.evaluation.report import REPORT_PATH

    write_report(build_report(load_dataset(), load_gold()))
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
    run.set_defaults(func=cmd_run)

    sub.add_parser("report", help="Genera docs/evaluacion.md").set_defaults(func=cmd_report)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
