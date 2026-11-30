"""
src/sgida/pipeline/train.py
===========================
`sgida-train`: banco de comparación del modelo de retrasos
(evolutivo B7-comparacion-modelos-mlflow; sustituye al entrenamiento
único de Random Forest de prediccion-ml-real).

Pasos:
  1. Datos (DuckDB, solo lectura): tablas de referencia con todos los
     vuelos de 2018-2021 y muestras de train / validación 2022 / test 2023.
  2. Features con `sgida.ml.features` (el mismo código que en inferencia).
  3. Cada familia (heurístico, logística, RF, LightGBM, CatBoost) entrena
     sus tareas; se mide en test 2023, se calcula tamaño y latencia, y se
     registra como un run hijo en MLflow.
  4. Elección (menor Brier dentro de los límites) y guardado del
     artefacto, la curva de calibración y la model card.

Uso:
    uv sync --group train
    uv run sgida-train                       # entrenamiento completo → models/ y docs/
    uv run sgida-train --sample-rows 50000   # prueba rápida → data/models/ (no publica)
    uv run sgida-train --families lightgbm,heuristic --no-mlflow
"""

from __future__ import annotations

import argparse
import importlib.metadata
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import joblib
import pandas as pd

from sgida.config.settings import PROJECT_ROOT, Settings
from sgida.ml.features import FEATURES, SMOOTHING_WEIGHT, build_features, build_reference_tables
from sgida.ml.predictor import FORMAT_VERSION, DelayPredictor
from sgida.pipeline.training import data as data_module
from sgida.pipeline.training import evaluate, model_card
from sgida.pipeline.training.families import FAMILIES, TASKS, FamilyResult, TrainingData, train_family

EXPERIMENT_NAME = "sgida-delay-model"
LIBRARIES = ["scikit-learn", "lightgbm", "catboost", "pandas", "numpy", "mlflow"]


def log(message: str) -> None:
    print(f"[sgida-train {datetime.now():%H:%M:%S}] {message}", flush=True)


def _require_training_dependencies() -> None:
    missing = []
    for module in ("mlflow", "lightgbm", "catboost", "matplotlib"):
        try:
            __import__(module)
        except ImportError:
            missing.append(module)
    if missing:
        sys.exit(
            f"Faltan dependencias de entrenamiento ({', '.join(missing)}). "
            "Instálalas con: uv sync --group train"
        )


def library_versions() -> dict[str, str]:
    versions = {}
    for name in LIBRARIES:
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = "no instalada"
    return versions


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------

def load_data(db_path: Path, train_rows: int, eval_rows: int, threshold: int):
    log(f"Leyendo {db_path} (solo lectura)")
    with duckdb.connect(str(db_path), read_only=True) as con:
        log(f"Tablas de referencia con todos los vuelos {data_module.TRAIN_YEARS[0]}-{data_module.TRAIN_YEARS[1]}")
        counts = data_module.load_reference_counts(con, data_module.TRAIN_YEARS, threshold)
        log(f"Muestras: train {train_rows:,} · validación {eval_rows:,} · test {eval_rows:,}")
        train = data_module.load_sample(con, data_module.TRAIN_YEARS, train_rows)
        val = data_module.load_sample(con, (data_module.VAL_YEAR, data_module.VAL_YEAR), eval_rows)
        test = data_module.load_sample(con, (data_module.TEST_YEAR, data_module.TEST_YEAR), eval_rows)
    tables = build_reference_tables(counts["route"], counts["airline"], counts["origin_hour"],
                                    data_module.TRAIN_YEARS)
    splits = data_module.prepare_splits(train, val, test, threshold)
    return tables, splits


# ---------------------------------------------------------------------------
# Evaluación de una familia
# ---------------------------------------------------------------------------

def evaluate_family(
    result: FamilyResult, test: TrainingData, test_no_date: TrainingData, tables, threshold: float
) -> dict[str, Any]:
    metrics: dict[str, float] = {}
    if result.has("disruption"):
        probability = result.proba(test)
        for key, value in evaluate.binary_metrics(test.delayed, probability, threshold).items():
            metrics[f"disruption.{key}"] = value
        if result.heuristic is None:
            raw = result.proba(test, calibrated=False)
            metrics["disruption.brier_uncalibrated"] = evaluate.binary_metrics(test.delayed, raw, threshold)["brier"]
        metrics["disruption.brier_no_date"] = evaluate.binary_metrics(
            test_no_date.delayed, result.proba(test_no_date), threshold)["brier"]
    for task in ("arr_delay", "dep_delay"):
        if result.has(task):
            for key, value in evaluate.regression_metrics(test.minutes(task), result.minutes(task, test)).items():
                metrics[f"{task}.{key}"] = value
    if result.has("cause"):
        for key, value in evaluate.cause_metrics(test.cause, result.cause(test)).items():
            metrics[f"cause.{key}"] = value

    info: dict[str, Any] = {
        "publishable": result.publishable,
        "train_seconds": result.train_seconds,
        "metrics": metrics,
        "size_mb": None,
        "latency_ms": None,
    }
    if result.publishable:
        artifact = build_artifact(result, tables, {}, {}, threshold)
        info["size_mb"] = evaluate.serialized_size_mb(artifact)
        predictor = DelayPredictor(artifact)
        row = test.raw.iloc[0]
        context = {"airline": row["airline"], "origin": row["origin"], "destination": row["destination"],
                   "month": int(row["month"]), "scheduled_dep": int(row["dep_hour"]) * 100,
                   "flight_date": str(row["flight_date"])[:10] if str(row["flight_date"]) != "NaT" else None}
        info["latency_ms"] = evaluate.median_latency_ms(lambda: predictor.predict(context))
    return info


def build_artifact(result: FamilyResult, tables, data_info: dict, metrics: dict, threshold: float) -> dict:
    # Ya evaluado en test: a partir de aquí se predice vuelo a vuelo.
    for model in result.models.values():
        model.use_single_thread()
    return {
        "format_version": FORMAT_VERSION,
        "family": result.name,
        "models": {task: result.models[task] for task in TASKS},
        "tables": tables,
        "features": FEATURES,
        "threshold_minutes": Settings.DELAY_THRESHOLD_MINUTES,
        "probability_threshold": threshold,
        "params": result.params,
        "best_iterations": result.best_iterations,
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data": data_info,
        "metrics": metrics,
        "library_versions": library_versions(),
    }


# ---------------------------------------------------------------------------
# MLflow
# ---------------------------------------------------------------------------

def _artifact_location(tracking_uri: str) -> str | None:
    """Con SQLite, los ficheros (gráficos, modelo) van a `artifacts/` junto a la base."""
    if tracking_uri.startswith("sqlite:///"):
        return (Path(tracking_uri.removeprefix("sqlite:///")).parent / "artifacts").resolve().as_uri()
    return None


class Tracker:
    """Envoltorio mínimo de MLflow para poder desactivarlo con --no-mlflow."""

    def __init__(self, enabled: bool, tracking_uri: str, experiment: str = EXPERIMENT_NAME) -> None:
        self.enabled = enabled
        if not enabled:
            return
        import mlflow

        self.mlflow = mlflow
        mlflow.set_tracking_uri(tracking_uri)
        # `experiment` permite reutilizarlo en el eval set (B10, experimento `sgida-eval`).
        if mlflow.get_experiment_by_name(experiment) is None:
            mlflow.create_experiment(experiment, artifact_location=_artifact_location(tracking_uri))
        mlflow.set_experiment(experiment)

    def start(self, name: str, nested: bool = False):
        if not self.enabled:
            from contextlib import nullcontext
            return nullcontext()
        return self.mlflow.start_run(run_name=name, nested=nested)

    def params(self, params: dict) -> None:
        if self.enabled and params:
            self.mlflow.log_params({k: str(v)[:500] for k, v in params.items()})

    def metrics(self, metrics: dict) -> None:
        if self.enabled:
            self.mlflow.log_metrics({k: float(v) for k, v in metrics.items() if v is not None})

    def tags(self, tags: dict) -> None:
        if self.enabled:
            self.mlflow.set_tags(tags)

    def artifact(self, path: Path) -> None:
        if self.enabled and path.exists():
            self.mlflow.log_artifact(str(path))


# ---------------------------------------------------------------------------
# Orquestación
# ---------------------------------------------------------------------------

def run(
    families: list[str],
    tables,
    splits,
    output_model: Path,
    output_card: Path,
    output_plot: Path,
    tracker: Tracker,
    params_override: dict[str, dict] | None = None,
    data_info: dict | None = None,
) -> dict[str, Any]:
    threshold = Settings.DISRUPTION_PROBABILITY_THRESHOLD
    log("Calculando features")
    train = TrainingData(splits.train, build_features(splits.train, tables))
    early = TrainingData(splits.val_early_stopping, build_features(splits.val_early_stopping, tables))
    calibration = TrainingData(splits.val_calibration, build_features(splits.val_calibration, tables))
    test = TrainingData(splits.test, build_features(splits.test, tables))
    no_date = splits.test.assign(flight_date=pd.NaT)
    test_no_date = TrainingData(no_date, build_features(no_date, tables))

    data_info = data_info or {}
    data_info.update({
        "train_years": f"{data_module.TRAIN_YEARS[0]}-{data_module.TRAIN_YEARS[1]}",
        "val_year": data_module.VAL_YEAR, "test_year": data_module.TEST_YEAR,
        "train_rows": len(splits.train),
        "val_rows": len(splits.val_early_stopping) + len(splits.val_calibration),
        "test_rows": len(splits.test),
        "train_delay_rate": float(splits.train["delayed"].mean()),
        "test_delay_rate": float(splits.test["delayed"].mean()),
    })

    summary: dict[str, dict[str, Any]] = {}
    results: dict[str, FamilyResult] = {}
    curves = {}
    with tracker.start(f"comparacion-{datetime.now():%Y%m%d-%H%M}"):
        tracker.params({**data_info, "date_mask_rate": data_module.DATE_MASK_RATE,
                        "smoothing_weight": SMOOTHING_WEIGHT, "random_state": data_module.RANDOM_STATE,
                        "probability_threshold": threshold, "features": ",".join(FEATURES),
                        **{f"version.{k}": v for k, v in library_versions().items()}})
        for name in families:
            log(f"Entrenando {name}")
            result = train_family(name, train, early, calibration, (params_override or {}).get(name))
            log(f"  {name}: {result.train_seconds:.0f} s; evaluando en test")
            info = evaluate_family(result, test, test_no_date, tables, threshold)
            summary[name], results[name] = info, result
            if result.has("disruption"):
                curves[model_card.FAMILY_LABELS[name]] = (test.delayed, result.proba(test))
            with tracker.start(name, nested=True):
                tracker.params({**result.params, **{f"best_iteration.{k}": v
                                                    for k, v in result.best_iterations.items()}})
                tracker.metrics({**info["metrics"], "train_seconds": info["train_seconds"],
                                 "size_mb": info["size_mb"], "latency_ms": info["latency_ms"]})
                tracker.tags({"family": name, "publishable": str(info["publishable"])})
            m = info["metrics"]
            minutes = f"MAE llegada {m['arr_delay.mae']:.2f}" if "arr_delay.mae" in m else "sin minutos"
            log(f"  {name}: Brier {m.get('disruption.brier', float('nan')):.4f} · {minutes}")

        winner, reasons = evaluate.select_family(summary)
        tracker.tags({"winner": str(winner)})
        output_plot.parent.mkdir(parents=True, exist_ok=True)
        evaluate.calibration_plot(curves, output_plot)
        tracker.artifact(output_plot)

        if winner is None:
            log("Ninguna familia cumple los límites; no se guarda modelo.")
            return {"winner": None, "summary": summary, "reasons": reasons}

        artifact = build_artifact(results[winner], tables, data_info, summary[winner]["metrics"], threshold)
        output_model.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(artifact, output_model, compress=3)
        log(f"Ganadora: {winner}. Modelo guardado en {output_model}")
        tracker.artifact(output_model)

        card = model_card.render(_card_context(winner, summary, reasons, artifact, data_info,
                                                output_model, output_card, output_plot, threshold))
        output_card.parent.mkdir(parents=True, exist_ok=True)
        output_card.write_text(card, encoding="utf-8")
        tracker.artifact(output_card)
        log(f"Model card en {output_card}")

    return {"winner": winner, "summary": summary, "reasons": reasons}


def _card_context(winner, summary, reasons, artifact, data_info, output_model, output_card, output_plot,
                  threshold) -> dict[str, Any]:
    info = summary[winner]
    m = info["metrics"]
    rate = data_info["test_delay_rate"]
    try:
        image = output_plot.relative_to(output_card.parent).as_posix()
    except ValueError:
        image = output_plot.name if output_plot.parent == output_card.parent else output_plot.as_posix()
    versions = artifact["library_versions"]
    return {
        "generated_at": artifact["trained_at"],
        "family": model_card.FAMILY_LABELS[winner],
        "size_mb": f"{Path(output_model).stat().st_size / 1_000_000:.1f}",
        "threshold_minutes": Settings.DELAY_THRESHOLD_MINUTES,
        "probability_threshold": threshold,
        "latency_ms": f"{info['latency_ms']:.1f}",
        "data_rows": "\n".join([
            f"| Entrenamiento | {data_info['train_years']} · {data_info['train_rows']:,} vuelos (muestra) |",
            f"| Validación | {data_info['val_year']} · {data_info['val_rows']:,} vuelos (mitad parada temprana, mitad calibración) |",
            f"| Test | {data_info['test_year']} · {data_info['test_rows']:,} vuelos |",
            f"| Tasa de retraso > {Settings.DELAY_THRESHOLD_MINUTES} min | train {data_info['train_delay_rate']:.1%} · test {rate:.1%} |",
        ]),
        "smoothing_weight": SMOOTHING_WEIGHT,
        "date_mask_pct": round(data_module.DATE_MASK_RATE * 100),
        "features": ", ".join(f"`{f}`" for f in FEATURES),
        "test_year": data_info["test_year"],
        "comparison_table": model_card.comparison_table(summary),
        "baseline_brier": f"{rate * (1 - rate):.3f}",
        "max_mb": f"{evaluate.MAX_ARTIFACT_MB:.0f}",
        "max_ms": f"{evaluate.MAX_LATENCY_MS:.0f}",
        "selection_table": model_card.selection_table(reasons),
        "calibration_image": image,
        "winner_positive_rate": f"{m['disruption.predicted_positive_rate'] * 100:.1f}",
        "winner_precision": f"{m['disruption.precision'] * 100:.1f}",
        "winner_recall": f"{m['disruption.recall'] * 100:.1f}",
        "random_state": data_module.RANDOM_STATE,
        # Ruta relativa a la raíz si es la de por defecto: la model card se
        # versiona y no debe llevar rutas de la máquina de quien entrena.
        "tracking_uri": Settings.MLFLOW_TRACKING_URI.replace(
            "sqlite:///" + PROJECT_ROOT.as_posix() + "/", "sqlite:///"),
        "library_versions": ", ".join(f"{k} {v}" for k, v in versions.items()),
    }


def main(argv: list[str] | None = None) -> None:
    """Punto de entrada del comando `sgida-train`."""
    parser = argparse.ArgumentParser(prog="sgida-train", description=__doc__.split("\n\n")[0])
    parser.add_argument("--sample-rows", type=int, default=None,
                        help="Prueba rápida: filas de train (validación y test, el 30 %%). "
                             "Escribe en data/models/ y no publica el modelo.")
    parser.add_argument("--families", default=",".join(FAMILIES),
                        help=f"Familias separadas por comas (por defecto todas: {','.join(FAMILIES)})")
    parser.add_argument("--no-mlflow", action="store_true", help="No registrar en MLflow")
    args = parser.parse_args(argv)

    _require_training_dependencies()
    families = [f.strip() for f in args.families.split(",") if f.strip()]
    unknown = set(families) - set(FAMILIES)
    if unknown:
        sys.exit(f"Familias desconocidas: {', '.join(sorted(unknown))}")

    trial = args.sample_rows is not None
    train_rows = args.sample_rows or data_module.TRAIN_ROWS
    eval_rows = max(1000, int(train_rows * 0.3)) if trial else data_module.TEST_ROWS
    if trial:
        out_dir = Path(Settings.DATA_DIR) / "models"
        output_model = out_dir / "delay_model_prueba.joblib"
        output_card = out_dir / "model_card_prueba.md"
        output_plot = out_dir / "calibration_prueba.png"
    else:
        output_model = Path(Settings.DELAY_MODEL_PATH)
        output_card = PROJECT_ROOT / "docs" / "model_card.md"
        output_plot = PROJECT_ROOT / "docs" / "img" / "calibration.png"

    start = time.perf_counter()
    tables, splits = load_data(Path(Settings.DB_PATH), train_rows, eval_rows, Settings.DELAY_THRESHOLD_MINUTES)
    tracker = Tracker(not args.no_mlflow, Settings.MLFLOW_TRACKING_URI)
    outcome = run(families, tables, splits, output_model, output_card, output_plot, tracker,
                  data_info={"mode": "prueba" if trial else "completo"})

    print()
    print(model_card.comparison_table(outcome["summary"]))
    print()
    for name, reason in outcome["reasons"].items():
        print(f"  {name}: {reason}")
    log(f"Terminado en {(time.perf_counter() - start) / 60:.1f} min")


if __name__ == "__main__":
    main()
