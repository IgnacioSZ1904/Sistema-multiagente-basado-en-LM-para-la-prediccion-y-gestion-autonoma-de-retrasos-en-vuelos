"""
Elige vuelos reales para el eval set (evolutivo B10-evaluacion-llm, T3).

Busca combinaciones aerolínea + ruta + mes + hora con historial suficiente,
las pasa por el modelo ML publicado y guarda una muestra equilibrada (la
mitad con disrupción prevista y la otra mitad sin ella) en
`evals/candidates.jsonl`. Con ese fichero se redactan las consultas de
los bloques `vuelo_completo`, `parcial` y `redaccion`.

Uso (en el PC con la base de datos y el modelo):

    uv run python scripts/eval_candidates.py --n 40
"""

from __future__ import annotations

import argparse
import json
import random

from sgida.config.db import get_connection
from sgida.config.settings import Settings
from sgida.evaluation.dataset import EVALS_DIR
from sgida.ml.predictor import DelayPredictor

SQL = """
    SELECT Marketing_Airline_Network AS airline,
           OriginCityName            AS origin,
           DestCityName              AS destination,
           Month                     AS month,
           (CRSDepTime // 100) * 100 AS scheduled_dep,
           COUNT(*)                  AS flights
    FROM flights
    WHERE ArrDelayMinutes IS NOT NULL
    GROUP BY ALL
    HAVING COUNT(*) >= $min_flights
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--n", type=int, default=40, help="Vuelos a guardar (mitad y mitad)")
    parser.add_argument("--min-flights", type=int, default=30, help="Historial mínimo por combinación")
    parser.add_argument("--seed", type=int, default=10)
    args = parser.parse_args()

    predictor = DelayPredictor.load(Settings.DELAY_MODEL_PATH)
    if predictor is None:
        raise SystemExit(f"No hay modelo publicado en {Settings.DELAY_MODEL_PATH}: ejecuta sgida-train antes.")

    rows = get_connection().execute(SQL, {"min_flights": args.min_flights}).fetchall()
    print(f"{len(rows)} combinaciones con al menos {args.min_flights} vuelos")
    random.Random(args.seed).shuffle(rows)

    half = args.n // 2
    picked: dict[bool, list[dict]] = {True: [], False: []}
    for airline, origin, destination, month, dep, flights in rows:
        if len(picked[True]) >= half and len(picked[False]) >= half:
            break
        fc = {"origin": origin, "destination": destination, "airline": airline,
              "month": int(month), "scheduled_dep": int(dep)}
        prediction = predictor.predict(fc)
        if prediction is None:
            continue
        bucket = picked[bool(prediction["is_disruption"])]
        if len(bucket) < half:
            bucket.append({**fc, "flights": int(flights),
                           "probability": round(float(prediction["disruption_probability"]), 3)})

    EVALS_DIR.mkdir(exist_ok=True)
    out = EVALS_DIR / "candidates.jsonl"
    with out.open("w", encoding="utf-8") as fh:
        for disruption in (True, False):
            for item in picked[disruption]:
                fh.write(json.dumps({**item, "is_disruption": disruption}, ensure_ascii=False) + "\n")
    print(f"Guardados {len(picked[True])} con disrupción y {len(picked[False])} sin ella en {out}")


if __name__ == "__main__":
    main()
