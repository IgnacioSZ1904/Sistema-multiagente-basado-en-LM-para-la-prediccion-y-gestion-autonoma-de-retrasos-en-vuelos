"""
src/sgida/pipeline/training/data.py
===================================
Datos para el banco de comparación (evolutivo B7-comparacion-modelos-mlflow).

Split temporal (P5-a):
  - train      2018-2021  muestra de TRAIN_ROWS vuelos
  - validación 2022       muestra de VAL_ROWS, partida en dos mitades:
                          A → parada temprana, B → calibración
  - test       2023       muestra de TEST_ROWS, solo para la tabla final

Las tablas de referencia (tasas históricas) se calculan con TODOS los
vuelos de los años de train, agregados en DuckDB (barato: una pasada).

Detalles de SQL heredados del entrenamiento anterior (siguen vigentes):
  - `USING SAMPLE` sobre una subconsulta ya filtrada; si no, DuckDB
    muestrea antes de filtrar y devuelve muchas menos filas.
  - `CRSDepTime // 100` (división entera); `CAST(x / 100 AS INT)`
    redondea y convierte 23:59 en la hora 24.
"""

from __future__ import annotations

from dataclasses import dataclass

import duckdb
import numpy as np
import pandas as pd

TRAIN_YEARS = (2018, 2021)
VAL_YEAR = 2022
TEST_YEAR = 2023

TRAIN_ROWS = 1_000_000
VAL_ROWS = 300_000
TEST_ROWS = 300_000

RANDOM_STATE = 42

# Fracción de vuelos a los que se les oculta la fecha (P4-b): el operador
# no siempre la da, y el modelo tiene que haber visto ese caso.
DATE_MASK_RATE = 0.3

# Orden = orden de desempate. security_delay se trata aparte (ver dominant_cause).
CAUSE_COLUMNS = ["carrier_delay", "weather_delay", "nas_delay", "late_aircraft_delay"]
CAUSE_LABELS = ["carrier", "weather", "nas", "late_aircraft"]
UNKNOWN_CAUSE = "unknown"


@dataclass
class Splits:
    train: pd.DataFrame
    val_early_stopping: pd.DataFrame
    val_calibration: pd.DataFrame
    test: pd.DataFrame


def _sample_sql(year_filter: str, rows: int, seed: int) -> str:
    # Única f-string con SQL del proyecto fuera de las tools: `USING SAMPLE`
    # no admite parámetros en DuckDB. Solo recibe enteros (int()) y un
    # filtro construido aquí con enteros; nunca texto de un usuario o del LLM.
    return f"""
        SELECT * FROM (
            SELECT
                Marketing_Airline_Network          AS airline,
                OriginCityName                     AS origin,
                DestCityName                       AS destination,
                Month                              AS month,
                (CRSDepTime // 100)                AS dep_hour,
                FlightDate                         AS flight_date,
                DepDelayMinutes                    AS dep_delay,
                ArrDelayMinutes                    AS arr_delay,
                COALESCE(CarrierDelay, 0)          AS carrier_delay,
                COALESCE(WeatherDelay, 0)          AS weather_delay,
                COALESCE(NASDelay, 0)              AS nas_delay,
                COALESCE(SecurityDelay, 0)         AS security_delay,
                COALESCE(LateAircraftDelay, 0)     AS late_aircraft_delay
            FROM flights
            WHERE {year_filter}
              AND DepDelayMinutes IS NOT NULL
              AND ArrDelayMinutes IS NOT NULL
              AND CRSDepTime IS NOT NULL
        ) USING SAMPLE {int(rows)} ROWS (reservoir, {int(seed)})
    """


def load_sample(con: duckdb.DuckDBPyConnection, years: tuple[int, int], rows: int) -> pd.DataFrame:
    year_filter = f"Year BETWEEN {int(years[0])} AND {int(years[1])}"
    return con.execute(_sample_sql(year_filter, rows, RANDOM_STATE)).fetchdf()


def load_reference_counts(
    con: duckdb.DuckDBPyConnection, years: tuple[int, int], threshold: int
) -> dict[str, pd.DataFrame]:
    """Recuentos por ruta, aerolínea y (origen, hora) de TODOS los vuelos de `years`."""
    params = {"y0": years[0], "y1": years[1], "thr": threshold}
    route = con.execute(
        """
        SELECT OriginCityName AS origin, DestCityName AS destination,
               COUNT(*) AS n,
               SUM(CASE WHEN ArrDelayMinutes > $thr THEN 1 ELSE 0 END) AS n_delayed,
               SUM(ArrDelayMinutes) AS sum_arr_delay,
               SUM(COALESCE(Distance, 0)) AS sum_distance
        FROM flights
        WHERE Year BETWEEN $y0 AND $y1 AND ArrDelayMinutes IS NOT NULL
        GROUP BY 1, 2
        """,
        params,
    ).fetchdf()
    airline = con.execute(
        """
        SELECT Marketing_Airline_Network AS airline, COUNT(*) AS n,
               SUM(CASE WHEN ArrDelayMinutes > $thr THEN 1 ELSE 0 END) AS n_delayed
        FROM flights
        WHERE Year BETWEEN $y0 AND $y1 AND ArrDelayMinutes IS NOT NULL
        GROUP BY 1
        """,
        params,
    ).fetchdf()
    origin_hour = con.execute(
        """
        SELECT OriginCityName AS origin, (CRSDepTime // 100) AS dep_hour, COUNT(*) AS n,
               SUM(CASE WHEN ArrDelayMinutes > $thr THEN 1 ELSE 0 END) AS n_delayed
        FROM flights
        WHERE Year BETWEEN $y0 AND $y1 AND ArrDelayMinutes IS NOT NULL AND CRSDepTime IS NOT NULL
        GROUP BY 1, 2
        """,
        params,
    ).fetchdf()
    return {"route": route, "airline": airline, "origin_hour": origin_hour}


def dominant_cause(causes: pd.DataFrame) -> np.ndarray:
    """
    Causa con más minutos, con el mismo desempate que el SQL de producción
    (carrier > weather > nas > late_aircraft; security solo si es
    estrictamente mayor), y "unknown" si ninguna tiene minutos. Sirve para
    un vuelo (sus minutos) o para un grupo (minutos medios).
    """
    values = causes[CAUSE_COLUMNS].to_numpy(dtype=float)
    best = values.argmax(axis=1)  # en empate, argmax da el primero = orden de desempate
    best_value = values[np.arange(len(values)), best]
    label = np.array(CAUSE_LABELS, dtype=object)[best]
    security = causes["security_delay"].to_numpy(dtype=float)
    label = np.where(security > best_value, "security", label)
    return np.where(np.maximum(best_value, security) <= 0, UNKNOWN_CAUSE, label)


def add_labels(df: pd.DataFrame, threshold: int) -> pd.DataFrame:
    """
    `delayed` (1 si llega con más de `threshold` min) y `cause` (causa
    dominante). Vectorizado: el `apply` fila a fila anterior tardaba
    minutos con 1M filas.
    """
    df = df.copy()
    df["delayed"] = (df["arr_delay"] > threshold).astype(int)
    df["cause"] = dominant_cause(df)
    return df


def mask_dates(df: pd.DataFrame, rate: float, seed: int) -> pd.DataFrame:
    df = df.copy()
    mask = np.random.default_rng(seed).random(len(df)) < rate
    df["flight_date"] = pd.to_datetime(df["flight_date"]).astype("datetime64[ns]")
    df.loc[mask, "flight_date"] = pd.NaT
    return df


def prepare_splits(
    train: pd.DataFrame, val: pd.DataFrame, test: pd.DataFrame, threshold: int
) -> Splits:
    """Etiquetas, fechas ocultas y división de la validación en dos mitades."""
    prepared = [
        mask_dates(add_labels(frame, threshold), DATE_MASK_RATE, RANDOM_STATE + i).reset_index(drop=True)
        for i, frame in enumerate((train, val, test))
    ]
    train, val, test = prepared
    half = np.random.default_rng(RANDOM_STATE).random(len(val)) < 0.5
    return Splits(
        train=train,
        val_early_stopping=val[half].reset_index(drop=True),
        val_calibration=val[~half].reset_index(drop=True),
        test=test,
    )
