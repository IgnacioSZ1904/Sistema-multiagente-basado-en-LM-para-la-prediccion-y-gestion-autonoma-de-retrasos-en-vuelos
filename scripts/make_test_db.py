"""
scripts/make_test_db.py
=======================
Genera `tests/fixtures/flights_sample.parquet`, la muestra real del
dataset que usa la suite de tests (evolutivo B3-ci-github-actions).

Se ejecuta una vez, en una máquina que tenga `data/Flight_Delay.parquet`:

    uv run python scripts/make_test_db.py

La muestra contiene:
  1. Los vuelos con origen Chicago, IL en marzo de 2019 entre las 12:00
     y las 19:59 (cubre los tests de Chicago -> Denver a las 14:00:
     estadísticas, alternativas, carga del aeropuerto y cascada).
  2. Las otras combinaciones concretas que citan los tests.
  3. Una muestra aleatoria fija (semilla 42) del resto, para que haya
     variedad de meses, horas, aerolíneas, rutas y causas.

Solo se guardan las columnas que usa el proyecto, para que el fichero
sea pequeño y pueda versionarse en git.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from sgida.config.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(Settings.PARQUET_PATH)
TARGET = ROOT / "tests" / "fixtures" / "flights_sample.parquet"

COLUMNS = [
    "Year", "Month", "DayofMonth", "FlightDate",
    "Marketing_Airline_Network", "OriginCityName", "DestCityName",
    "CRSDepTime", "CRSArrTime", "DepTime", "ArrTime",
    "DepDelay", "DepDelayMinutes", "ArrDelay", "ArrDelayMinutes",
    "TaxiOut", "TaxiIn", "WheelsOff", "WheelsOn",
    "CRSElapsedTime", "ActualElapsedTime", "AirTime",
    "Distance", "DistanceGroup",
    "CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay",
]

RANDOM_ROWS = 5000


def main() -> None:
    if not SOURCE.exists():
        raise SystemExit(f"No se encuentra {SOURCE}. Descarga el dataset primero (ver README).")

    TARGET.parent.mkdir(parents=True, exist_ok=True)
    cols = ", ".join(COLUMNS)

    sql = f"""
        WITH src AS (SELECT {cols} FROM read_parquet($source)),
        focused AS (
            SELECT * FROM src
            WHERE Year = 2019
              AND (
                    (OriginCityName = 'Chicago, IL' AND Month = 3
                     AND CRSDepTime BETWEEN 1200 AND 1959)
                 OR (OriginCityName = 'New York, NY' AND DestCityName = 'Los Angeles, CA'
                     AND Month = 6)
                 OR (OriginCityName = 'Denver, CO' AND DestCityName = 'Chicago, IL'
                     AND Month = 12)
              )
        ),
        random_rest AS (
            SELECT * FROM src USING SAMPLE reservoir({RANDOM_ROWS} ROWS) REPEATABLE (42)
        )
        SELECT * FROM focused
        UNION ALL
        SELECT * FROM random_rest
    """
    with duckdb.connect() as con:
        con.execute(
            f"COPY ({sql}) TO $target (FORMAT parquet, COMPRESSION zstd)",
            {"source": str(SOURCE), "target": str(TARGET)},
        )
        rows = con.execute("SELECT COUNT(*) FROM read_parquet($t)", {"t": str(TARGET)}).fetchone()[0]

    size_kb = TARGET.stat().st_size / 1024
    print(f"Muestra generada: {TARGET} ({rows} filas, {size_kb:.0f} KB)")


if __name__ == "__main__":
    main()
