"""
src/sgida/ml/features.py
========================
Features del modelo de retrasos (evolutivo B7-comparacion-modelos-mlflow).

Este módulo lo usan **tanto el entrenamiento** (`sgida-train`) **como la
inferencia** (`ml/predictor.py`, desde el agente analítico). Que sea el
mismo código evita el *training-serving skew*: que el modelo reciba en
producción algo calculado de forma ligeramente distinta a lo que vio al
entrenar (p. ej. una ciudad en minúsculas o la hora redondeada distinto),
lo que lo degrada sin dar ningún error.

Tres grupos de features:
  1. Del vuelo: aerolínea, origen, destino, mes y hora programada.
  2. Históricas: tasa de retraso y retraso medio de la ruta, del
     aeropuerto de origen, de la aerolínea y del aeropuerto a esa hora,
     más la distancia de la ruta. Salen de `ReferenceTables`, calculadas
     SOLO con los años de entrenamiento (si incluyeran los años de
     evaluación, el modelo «vería» el resultado que tiene que predecir:
     fuga de datos).
  3. De calendario: día de la semana y distancia al festivo federal de
     EE. UU. más cercano. Solo existen si se conoce la fecha del vuelo;
     si no, van como «desconocido» (NaN / "UNKNOWN").
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import numpy as np
import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar

CATEGORICAL_FEATURES = ["airline", "origin", "destination", "day_of_week"]
NUMERIC_FEATURES = [
    "month",
    "dep_hour",
    "distance",
    "route_delay_rate",
    "route_mean_arr_delay",
    "origin_delay_rate",
    "airline_delay_rate",
    "origin_hour_delay_rate",
    "days_to_holiday",
]
FEATURES = CATEGORICAL_FEATURES + NUMERIC_FEATURES

UNKNOWN = "UNKNOWN"

# Suavizado de las tasas históricas: una ruta con pocos vuelos se acerca a
# la tasa global. Con m = 50, una ruta con 50 vuelos pesa mitad su propia
# tasa y mitad la global; con 5.000 vuelos, casi solo la suya.
SMOOTHING_WEIGHT = 50

# Días máximos a un festivo que se distinguen; más lejos se trata igual.
HOLIDAY_WINDOW_DAYS = 7


def normalize_city(name: Any) -> str:
    """'  Concord, NC ' y 'CONCORD, NC' son la misma ciudad (hallazgo de B4)."""
    return " ".join(str(name).split()).upper()


def normalize_airline(code: Any) -> str:
    return str(code).strip().upper()


# ---------------------------------------------------------------------------
# Tablas de referencia (features históricas)
# ---------------------------------------------------------------------------

@dataclass
class ReferenceTables:
    """
    Tasas históricas ya suavizadas, indexadas por su clave. Se guardan
    dentro del artefacto del modelo, así que la inferencia no necesita
    consultar DuckDB.
    """

    global_delay_rate: float
    global_mean_arr_delay: float
    route: pd.DataFrame        # índice (origin, destination): delay_rate, mean_arr_delay, distance
    origin: pd.DataFrame       # índice origin: delay_rate
    airline: pd.DataFrame      # índice airline: delay_rate
    origin_hour: pd.DataFrame  # índice (origin, dep_hour): delay_rate
    years: tuple[int, int]     # años con los que se calcularon (para la model card)

    def knows_route(self, origin: str, destination: str) -> bool:
        return (normalize_city(origin), normalize_city(destination)) in self.route.index

    def lookups(self) -> dict[str, dict]:
        """
        Las tablas como diccionarios de Python, para `flight_features` (un
        solo vuelo). Se construyen la primera vez y no se guardan en el
        artefacto (ver `__getstate__`).
        """
        cached = self.__dict__.get("_lookups")
        if cached is None:
            cached = {
                "route": {key: tuple(values) for key, values in zip(
                    self.route.index, self.route[["delay_rate", "mean_arr_delay", "distance"]].to_numpy())},
                "origin": self.origin["delay_rate"].to_dict(),
                "airline": self.airline["delay_rate"].to_dict(),
                "origin_hour": {(o, int(h)): v for (o, h), v in self.origin_hour["delay_rate"].items()},
            }
            self.__dict__["_lookups"] = cached
        return cached

    def __getstate__(self) -> dict:
        state = dict(self.__dict__)
        state.pop("_lookups", None)
        return state


def _smoothed(n_delayed: pd.Series, n: pd.Series, prior: float) -> pd.Series:
    return (n_delayed + SMOOTHING_WEIGHT * prior) / (n + SMOOTHING_WEIGHT)


def build_reference_tables(
    route_counts: pd.DataFrame,
    airline_counts: pd.DataFrame,
    origin_hour_counts: pd.DataFrame,
    years: tuple[int, int],
) -> ReferenceTables:
    """
    Construye las tablas a partir de recuentos agregados (los calcula
    DuckDB sobre todos los vuelos de los años de entrenamiento, ver
    `pipeline/training/data.py`). Columnas esperadas:

      route_counts:       origin, destination, n, n_delayed, sum_arr_delay, sum_distance
      airline_counts:     airline, n, n_delayed
      origin_hour_counts: origin, dep_hour, n, n_delayed

    Los nombres se normalizan aquí y se vuelve a agrupar, así que dos
    grafías de la misma ciudad suman sus vuelos.
    """
    routes = route_counts.assign(
        origin=route_counts["origin"].map(normalize_city),
        destination=route_counts["destination"].map(normalize_city),
    ).groupby(["origin", "destination"])[["n", "n_delayed", "sum_arr_delay", "sum_distance"]].sum()

    total_n = routes["n"].sum()
    global_rate = float(routes["n_delayed"].sum() / total_n)
    global_mean = float(routes["sum_arr_delay"].sum() / total_n)

    route = pd.DataFrame({
        "delay_rate": _smoothed(routes["n_delayed"], routes["n"], global_rate),
        "mean_arr_delay": (routes["sum_arr_delay"] + SMOOTHING_WEIGHT * global_mean)
        / (routes["n"] + SMOOTHING_WEIGHT),
        "distance": routes["sum_distance"] / routes["n"],
    })

    origins = routes.groupby(level="origin")[["n", "n_delayed"]].sum()
    origin = pd.DataFrame({"delay_rate": _smoothed(origins["n_delayed"], origins["n"], global_rate)})

    airlines = airline_counts.assign(airline=airline_counts["airline"].map(normalize_airline)) \
        .groupby("airline")[["n", "n_delayed"]].sum()
    airline = pd.DataFrame({"delay_rate": _smoothed(airlines["n_delayed"], airlines["n"], global_rate)})

    oh = origin_hour_counts.assign(origin=origin_hour_counts["origin"].map(normalize_city)) \
        .groupby(["origin", "dep_hour"])[["n", "n_delayed"]].sum()
    # El prior de cada (aeropuerto, hora) es la tasa de su aeropuerto, no la global.
    oh_prior = origin["delay_rate"].reindex(oh.index.get_level_values("origin")).to_numpy()
    origin_hour = pd.DataFrame({"delay_rate": (oh["n_delayed"] + SMOOTHING_WEIGHT * oh_prior)
                                / (oh["n"] + SMOOTHING_WEIGHT)})

    return ReferenceTables(
        global_delay_rate=global_rate,
        global_mean_arr_delay=global_mean,
        route=route,
        origin=origin,
        airline=airline,
        origin_hour=origin_hour,
        years=years,
    )


# ---------------------------------------------------------------------------
# Calendario
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _holidays() -> np.ndarray:
    dates = USFederalHolidayCalendar().holidays(start="2010-01-01", end="2035-12-31")
    return dates.values.astype("datetime64[D]")


def _days_to_holiday(days: np.ndarray) -> np.ndarray:
    """Días con signo al festivo más cercano, recortado a ±HOLIDAY_WINDOW_DAYS."""
    holidays = _holidays()
    idx = np.searchsorted(holidays, days)
    after = holidays[np.clip(idx, 0, len(holidays) - 1)]
    before = holidays[np.clip(idx - 1, 0, len(holidays) - 1)]
    to_next = (after - days).astype(int)
    to_prev = (before - days).astype(int)  # <= 0
    nearest = np.where(np.abs(to_prev) < np.abs(to_next), to_prev, to_next)
    return np.clip(nearest, -HOLIDAY_WINDOW_DAYS, HOLIDAY_WINDOW_DAYS).astype(float)


def calendar_features(dates: pd.Series) -> pd.DataFrame:
    """
    `day_of_week` ("0".."6", lunes = "0") y `days_to_holiday` (días con
    signo al festivo más cercano: −2 = dos días después de un festivo,
    3 = faltan tres días; recortado a ±7). Fecha desconocida → UNKNOWN / NaN.
    """
    parsed = pd.to_datetime(dates, errors="coerce")
    known = parsed.notna().to_numpy()

    day_of_week = np.full(len(parsed), UNKNOWN, dtype=object)
    day_of_week[known] = parsed[known].dt.day_of_week.astype(str).to_numpy()

    days_to_holiday = np.full(len(parsed), np.nan)
    if known.any():
        days_to_holiday[known] = _days_to_holiday(parsed[known].to_numpy().astype("datetime64[D]"))

    return pd.DataFrame({"day_of_week": day_of_week, "days_to_holiday": days_to_holiday}, index=dates.index)


# ---------------------------------------------------------------------------
# Matriz de features
# ---------------------------------------------------------------------------

def build_features(flights: pd.DataFrame, tables: ReferenceTables) -> pd.DataFrame:
    """
    Convierte vuelos en la matriz que reciben los modelos (columnas
    `FEATURES`, mismo orden siempre). `flights` necesita las columnas
    airline, origin, destination, month, dep_hour y flight_date (puede
    ser nula). Sirve igual para 1M filas de entrenamiento que para el
    único vuelo de una consulta.
    """
    airline = flights["airline"].map(normalize_airline)
    origin = flights["origin"].map(normalize_city)
    destination = flights["destination"].map(normalize_city)
    dep_hour = flights["dep_hour"].astype(float)

    route_keys = pd.MultiIndex.from_arrays([origin, destination])
    route = tables.route.reindex(route_keys)
    origin_hour = tables.origin_hour.reindex(pd.MultiIndex.from_arrays([origin, dep_hour.astype(int)]))
    origin_rate = tables.origin["delay_rate"].reindex(origin).to_numpy()

    calendar = calendar_features(flights["flight_date"])

    frame = pd.DataFrame({
        "airline": airline.to_numpy(),
        "origin": origin.to_numpy(),
        "destination": destination.to_numpy(),
        "day_of_week": calendar["day_of_week"].to_numpy(),
        "month": flights["month"].astype(float).to_numpy(),
        "dep_hour": dep_hour.to_numpy(),
        "distance": route["distance"].to_numpy(),
        # Sin datos de la ruta/aeropuerto: la tasa global (lo que daría el suavizado con 0 vuelos).
        "route_delay_rate": route["delay_rate"].fillna(tables.global_delay_rate).to_numpy(),
        "route_mean_arr_delay": route["mean_arr_delay"].fillna(tables.global_mean_arr_delay).to_numpy(),
        "origin_delay_rate": np.where(np.isnan(origin_rate), tables.global_delay_rate, origin_rate),
        "airline_delay_rate": tables.airline["delay_rate"].reindex(airline)
        .fillna(tables.global_delay_rate).to_numpy(),
        "origin_hour_delay_rate": origin_hour["delay_rate"].to_numpy(),
        "days_to_holiday": calendar["days_to_holiday"].to_numpy(),
    }, index=flights.index)
    frame["origin_hour_delay_rate"] = frame["origin_hour_delay_rate"].fillna(frame["origin_delay_rate"])
    return frame[FEATURES]


def flight_context_to_frame(flight_context: dict[str, Any]) -> pd.DataFrame | None:
    """
    Un vuelo de una consulta (`FlightContext`) en el formato de
    `build_features`. None si falta un dato obligatorio. La fecha es
    opcional (P4-b): sin ella, las features de calendario van vacías.
    """
    required = ("airline", "origin", "destination", "month", "scheduled_dep")
    if any(flight_context.get(key) in (None, "") for key in required):
        return None
    return pd.DataFrame([{
        "airline": flight_context["airline"],
        "origin": flight_context["origin"],
        "destination": flight_context["destination"],
        "month": int(flight_context["month"]),
        "dep_hour": int(flight_context["scheduled_dep"]) // 100,
        "flight_date": flight_context.get("flight_date"),
    }])


def flight_features(flight_context: dict[str, Any], tables: ReferenceTables) -> pd.DataFrame | None:
    """
    Igual que `build_features(flight_context_to_frame(ctx), tables)`, pero
    para un único vuelo y con diccionarios en vez de operaciones de pandas
    (≈0,5 ms frente a ≈5 ms). Es la que usa la API en cada consulta; un
    test comprueba que da exactamente lo mismo que `build_features` (la del
    entrenamiento), para que no haya diferencias entre entrenar y servir.
    """
    required = ("airline", "origin", "destination", "month", "scheduled_dep")
    if any(flight_context.get(key) in (None, "") for key in required):
        return None
    lookups = tables.lookups()
    airline = normalize_airline(flight_context["airline"])
    origin = normalize_city(flight_context["origin"])
    destination = normalize_city(flight_context["destination"])
    dep_hour = int(flight_context["scheduled_dep"]) // 100

    route = lookups["route"].get((origin, destination))
    origin_rate = lookups["origin"].get(origin, tables.global_delay_rate)

    day_of_week, days_to_holiday = UNKNOWN, np.nan
    date = pd.to_datetime(flight_context.get("flight_date"), errors="coerce")
    if not pd.isna(date):
        day_of_week = str(date.day_of_week)
        days_to_holiday = float(_days_to_holiday(np.array([date.to_datetime64()], dtype="datetime64[D]"))[0])

    row = {
        "airline": airline,
        "origin": origin,
        "destination": destination,
        "day_of_week": day_of_week,
        "month": float(int(flight_context["month"])),
        "dep_hour": float(dep_hour),
        "distance": route[2] if route else np.nan,
        "route_delay_rate": route[0] if route else tables.global_delay_rate,
        "route_mean_arr_delay": route[1] if route else tables.global_mean_arr_delay,
        "origin_delay_rate": origin_rate,
        "airline_delay_rate": lookups["airline"].get(airline, tables.global_delay_rate),
        "origin_hour_delay_rate": lookups["origin_hour"].get((origin, dep_hour), origin_rate),
        "days_to_holiday": days_to_holiday,
    }
    return pd.DataFrame([row], columns=FEATURES)
