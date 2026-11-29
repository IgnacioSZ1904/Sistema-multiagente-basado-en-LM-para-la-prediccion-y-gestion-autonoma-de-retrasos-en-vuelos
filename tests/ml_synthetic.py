"""
tests/ml_synthetic.py
=====================
Vuelos sintéticos para los tests del modelo de retrasos (evolutivo
B7-comparacion-modelos-mlflow). Tienen la misma forma que lo que lee
`pipeline/training/data.py` de DuckDB, con patrones aprendibles: una
ruta, una aerolínea y las horas de tarde se retrasan más.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

AIRLINES = ["AA", "DL", "UA", "WN"]
CITIES = ["Chicago, IL", "New York, NY", "Denver, CO", "Atlanta, GA", "Concord, NC"]


def synthetic_flights(n: int, years: tuple[int, int], seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    origin = rng.choice(CITIES, n)
    destination = rng.choice(CITIES, n)
    airline = rng.choice(AIRLINES, n)
    dep_hour = rng.integers(5, 23, n)
    start = np.datetime64(f"{years[0]}-01-01")
    days = (np.datetime64(f"{years[1] + 1}-01-01") - start).astype(int)
    flight_date = start + rng.integers(0, days, n).astype("timedelta64[D]")

    risk = (
        0.08
        + 0.25 * ((origin == "Chicago, IL") & (destination == "Denver, CO"))
        + 0.15 * (airline == "WN")
        + 0.12 * (dep_hour >= 17)
    )
    delayed = rng.random(n) < risk
    arr_delay = np.where(delayed, rng.gamma(2.0, 25.0, n) + 16, rng.gamma(1.0, 4.0, n))
    dep_delay = np.clip(arr_delay + rng.normal(0, 5, n), 0, None)
    weather = np.where(delayed & (dep_hour >= 17), arr_delay * 0.7, 0.0)
    carrier = np.where(delayed & (dep_hour < 17), arr_delay * 0.6, 0.0)

    return pd.DataFrame({
        "airline": airline,
        "origin": origin,
        "destination": destination,
        "month": pd.DatetimeIndex(flight_date).month.to_numpy(),
        "dep_hour": dep_hour,
        "flight_date": pd.to_datetime(flight_date),
        "dep_delay": dep_delay,
        "arr_delay": arr_delay,
        "carrier_delay": carrier,
        "weather_delay": weather,
        "nas_delay": np.zeros(n),
        "security_delay": np.zeros(n),
        "late_aircraft_delay": np.zeros(n),
        "distance": 500.0 + 100 * np.array([CITIES.index(c) for c in destination]),
    })


def counts_from(flights: pd.DataFrame, threshold: int) -> dict[str, pd.DataFrame]:
    """Equivalente en pandas de `data.load_reference_counts` (que lo hace en DuckDB)."""
    f = flights.assign(n=1, n_delayed=(flights["arr_delay"] > threshold).astype(int))
    route = f.groupby(["origin", "destination"], as_index=False).agg(
        n=("n", "sum"), n_delayed=("n_delayed", "sum"),
        sum_arr_delay=("arr_delay", "sum"), sum_distance=("distance", "sum"))
    airline = f.groupby("airline", as_index=False).agg(n=("n", "sum"), n_delayed=("n_delayed", "sum"))
    origin_hour = f.groupby(["origin", "dep_hour"], as_index=False).agg(
        n=("n", "sum"), n_delayed=("n_delayed", "sum"))
    return {"route": route, "airline": airline, "origin_hour": origin_hour}
