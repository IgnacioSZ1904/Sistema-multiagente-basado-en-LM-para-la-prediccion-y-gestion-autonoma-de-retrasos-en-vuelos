"""
scripts/umbral_disrupcion.py
============================
Ayuda a elegir `DISRUPTION_PROBABILITY_THRESHOLD` (evolutivo
B7-comparacion-modelos-mlflow).

Con el modelo publicado, calcula para varios umbrales qué porcentaje de
vuelos se marcaría como disrupción, cuántos de ellos se retrasan de verdad
(precisión) y qué parte de los retrasos se detecta (recall).

El umbral se elige mirando VALIDACIÓN (2022); el test (2023) se muestra
solo para comprobar que el comportamiento se mantiene. Elegirlo mirando
el test sería hacer trampa: el test dejaría de ser una medida limpia.

    uv run python scripts/umbral_disrupcion.py
"""

from __future__ import annotations

import duckdb
import numpy as np

from sgida.config.settings import Settings
from sgida.ml.features import build_features
from sgida.ml.predictor import DelayPredictor
from sgida.pipeline.training import data

ROWS = 200_000
THRESHOLDS = [0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50]


def table(year: int, predictor: DelayPredictor, con) -> None:
    flights = data.add_labels(data.load_sample(con, (year, year), ROWS), Settings.DELAY_THRESHOLD_MINUTES)
    probability = predictor.models["disruption"].predict_proba(build_features(flights, predictor.tables))
    delayed = flights["delayed"].to_numpy() == 1
    print(f"\n{year}: {len(flights):,} vuelos · tasa real de retraso {delayed.mean():.1%}")
    print("| Umbral | Marcados | Precisión | Recall |")
    print("|---|---|---|---|")
    for threshold in THRESHOLDS:
        marked = probability >= threshold
        precision = delayed[marked].mean() if marked.any() else float("nan")
        recall = (marked & delayed).sum() / delayed.sum()
        print(f"| {threshold:.2f} | {marked.mean():.1%} | {precision:.1%} | {recall:.1%} |")
    print(f"Probabilidad predicha: mediana {np.median(probability):.2f} · p90 {np.quantile(probability, 0.9):.2f} "
          f"· máx {probability.max():.2f}")


def main() -> None:
    predictor = DelayPredictor.load(Settings.DELAY_MODEL_PATH)
    if predictor is None:
        raise SystemExit("No hay modelo publicado; ejecuta antes `uv run sgida-train`.")
    with duckdb.connect(str(Settings.DB_PATH), read_only=True) as con:
        table(data.VAL_YEAR, predictor, con)
        table(data.TEST_YEAR, predictor, con)


if __name__ == "__main__":
    main()
