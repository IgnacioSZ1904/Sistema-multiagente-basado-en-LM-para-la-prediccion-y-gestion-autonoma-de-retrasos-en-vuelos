"""
src/sgida/tools/analytical_tools.py
===================================
Herramientas LangChain del agente analítico.

Cada función está decorada con @tool para que LangChain pueda
invocarla de forma autónoma. Todas devuelven JSON serializable.

Desde B4-datos-vista-agregados:
  - Las consultas generales (top aeropuertos/aerolíneas/rutas, por mes,
    por hora y causas) leen tablas agregadas precalculadas. Desde B23,
    todas leen `agg_cube` y admiten filtros opcionales. Las construye `src/sgida/pipeline/ingestion.py::build_schema`.
  - Las consultas de un vuelo concreto leen la vista `flights` (el
    Parquet completo), filtrando por ruta, mes y hora.

Columnas disponibles en la vista `flights`:
  Year, Month, DayofMonth, FlightDate
  Marketing_Airline_Network, OriginCityName, DestCityName
  CRSDepTime, DepTime, DepDelay, DepDelayMinutes
  CRSArrTime, ArrTime, ArrDelay, ArrDelayMinutes
  TaxiOut, TaxiIn, WheelsOff, WheelsOn
  CRSElapsedTime, ActualElapsedTime, AirTime
  Distance, DistanceGroup
  CarrierDelay, WeatherDelay, NASDelay, SecurityDelay, LateAircraftDelay
"""

from __future__ import annotations

import json
from typing import Optional

from langchain_core.tools import tool

from sgida.config.db import query
from sgida.config.settings import Settings
from sgida.tools.normalization import parse_month, parse_time


# ---------------------------------------------------------------------------
# Filtros de las tools exploratorias (B23-filtros-tools-exploratorias)
# ---------------------------------------------------------------------------
#
# Las 6 tools exploratorias suman sobre `agg_cube` (una fila por aerolínea,
# origen, destino, mes y hora). Los filtros son opcionales: sin ninguno,
# cada tool devuelve lo mismo que antes leyendo las `agg_*` de B4.
# Los nombres de columna salen de una lista fija; los valores van siempre
# como parámetros (regla de B1).

# Los filtros se anotan `str = None` / `int = None` (y no Optional[...]) a
# propósito: el esquema JSON que ve el LLM queda en la mitad de caracteres
# (sin el `anyOf` con null). B16: cada carácter del esquema es un token.

MIN_FLIGHTS = 10
"""Vuelos mínimos por grupo para que una media se muestre (B23, P4)."""

# Filtro común, 100 % parametrizado (regla de B1: nada de f-strings con
# SQL). Un parámetro a NULL desactiva su filtro.
_FILTER_SQL = """
    ($airline IS NULL OR airline = $airline)
    AND ($origin IS NULL OR origin = $origin)
    AND ($month IS NULL OR month = $month)
    AND ($hour IS NULL OR hour = $hour)
"""


def _params(**filters) -> tuple[dict, int]:
    """
    Parámetros de `_FILTER_SQL` (los que la tool no admite quedan a NULL)
    y mínimo de vuelos por grupo: MIN_FLIGHTS con filtros, 1 sin ellos
    (así, sin filtros, cada tool devuelve lo mismo que en B4).
    """
    active = {k: v for k, v in filters.items() if v not in (None, "")}
    params = {k: active.get(k) for k in ("airline", "origin", "month", "hour")}
    return params, (MIN_FLIGHTS if active else 1)


def _result(rows: list[dict], filters: dict) -> str:
    """Filas en JSON, o un error si los filtros dejan sin datos suficientes."""
    if not rows and any(v not in (None, "") for v in filters.values()):
        return json.dumps(
            {"error": f"Sin datos suficientes (mín. {MIN_FLIGHTS} vuelos) con esos filtros"},
            ensure_ascii=False,
        )
    return json.dumps(rows, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Herramientas
# ---------------------------------------------------------------------------

@tool
def get_top_delay_airports(
    limit: int = 10,
    airline: str = None,
    month: int = None,
    hour: int = None,
) -> str:
    """Aeropuertos de origen con más retraso medio en salida. Filtros opcionales: airline, month (1-12), hour (0-23)."""
    # Devuelve JSON: origin, avg_dep_delay_min, total_flights, pct_delayed.
    # (B16: el docstring es lo que ve el LLM; las notas van en comentarios.)
    filters = {"airline": airline, "month": month, "hour": hour}
    params, min_flights = _params(**filters)
    if min_flights == 1:
        # Sin filtros, «> 100» como el top de rutas (decisión de Ignacio,
        # B23): si no, gana un aeropuerto con un puñado de vuelos.
        min_flights = 101
    sql = """
        SELECT
            origin,
            ROUND(SUM(dep_delay_sum) / SUM(n_dep), 2)               AS avg_dep_delay_min,
            SUM(n_dep)                                              AS total_flights,
            ROUND(100.0 * SUM(n_dep_delayed) / SUM(n_dep), 2)       AS pct_delayed
        FROM agg_cube
        WHERE """ + _FILTER_SQL + """
        GROUP BY origin
        HAVING SUM(n_dep) >= $min_flights
        ORDER BY avg_dep_delay_min DESC
        LIMIT $limit
    """
    rows = query(sql, {**params, "limit": limit, "min_flights": min_flights})
    return _result(rows, filters)


@tool
def get_top_delay_airlines(
    limit: int = 10,
    origin: str = None,
    month: int = None,
    hour: int = None,
) -> str:
    """Aerolíneas con más retraso medio en llegada. Filtros opcionales: origin (aeropuerto), month (1-12), hour (0-23)."""
    # Devuelve JSON: airline, avg_arr_delay_min, total_flights, pct_delayed.
    filters = {"origin": origin, "month": month, "hour": hour}
    params, min_flights = _params(**filters)
    if min_flights == 1:
        # Sin filtros, «> 100» como el top de rutas (decisión de Ignacio,
        # B23): si no, gana un aeropuerto con un puñado de vuelos.
        min_flights = 101
    sql = """
        SELECT
            airline,
            ROUND(SUM(arr_delay_sum) / SUM(n_arr), 2)               AS avg_arr_delay_min,
            SUM(n_arr)                                              AS total_flights,
            ROUND(100.0 * SUM(n_arr_delayed) / SUM(n_arr), 2)       AS pct_delayed
        FROM agg_cube
        WHERE """ + _FILTER_SQL + """
        GROUP BY airline
        HAVING SUM(n_arr) >= $min_flights
        ORDER BY avg_arr_delay_min DESC
        LIMIT $limit
    """
    rows = query(sql, {**params, "limit": limit, "min_flights": min_flights})
    return _result(rows, filters)


@tool
def get_top_delay_routes(
    limit: int = 10,
    airline: str = None,
    origin: str = None,
    month: int = None,
    hour: int = None,
) -> str:
    """Rutas con más retraso medio en llegada. Filtros opcionales: airline, origin, month (1-12), hour (0-23)."""
    # Devuelve JSON: origin, destination, avg_arr_delay_min, total_flights.
    # Sin filtros se mantiene el mínimo histórico de 100 vuelos por ruta;
    # con filtros, MIN_FLIGHTS.
    filters = {"airline": airline, "origin": origin, "month": month, "hour": hour}
    params, min_flights = _params(**filters)
    if min_flights == 1:
        min_flights = 101  # sin filtros, el «> 100» de siempre
    sql = """
        SELECT
            origin,
            destination,
            ROUND(SUM(arr_delay_sum) / SUM(n_arr), 2)               AS avg_arr_delay_min,
            SUM(n_arr)                                              AS total_flights
        FROM agg_cube
        WHERE """ + _FILTER_SQL + """
        GROUP BY origin, destination
        HAVING SUM(n_arr) >= $min_flights
        ORDER BY avg_arr_delay_min DESC
        LIMIT $limit
    """
    rows = query(sql, {**params, "limit": limit, "min_flights": min_flights})
    return _result(rows, filters)


@tool
def get_delay_by_month(
    airline: str = None,
    origin: str = None,
    hour: int = None,
) -> str:
    """Retraso medio en llegada por mes (1-12). Filtros opcionales: airline, origin, hour (0-23)."""
    # Devuelve JSON: month, avg_arr_delay_min, total_flights.
    filters = {"airline": airline, "origin": origin, "hour": hour}
    params, min_flights = _params(**filters)
    sql = """
        SELECT
            month,
            ROUND(SUM(arr_delay_sum) / SUM(n_arr), 2)               AS avg_arr_delay_min,
            SUM(n_arr)                                              AS total_flights
        FROM agg_cube
        WHERE """ + _FILTER_SQL + """
        GROUP BY month
        HAVING SUM(n_arr) >= $min_flights
        ORDER BY month
    """
    rows = query(sql, {**params, "min_flights": min_flights})
    return _result(rows, filters)


@tool
def get_delay_by_hour(
    airline: str = None,
    origin: str = None,
    month: int = None,
) -> str:
    """Retraso medio en salida por hora programada (0-23). Filtros opcionales: airline, origin, month (1-12)."""
    # La hora sale de CRSDepTime (HHMM, ej. 830 → hora 8).
    # Devuelve JSON: hour, avg_dep_delay_min, total_flights.
    filters = {"airline": airline, "origin": origin, "month": month}
    params, min_flights = _params(**filters)
    sql = """
        SELECT
            hour,
            ROUND(SUM(dep_delay_sum) / SUM(n_dep), 2)               AS avg_dep_delay_min,
            SUM(n_dep)                                              AS total_flights
        FROM agg_cube
        WHERE hour IS NOT NULL AND """ + _FILTER_SQL + """
        GROUP BY hour
        HAVING SUM(n_dep) >= $min_flights
        ORDER BY hour
    """
    rows = query(sql, {**params, "min_flights": min_flights})
    return _result(rows, filters)


@tool
def get_delay_causes_breakdown(
    airline: str = None,
    origin: str = None,
    month: int = None,
    hour: int = None,
) -> str:
    """Porcentaje de minutos de retraso por causa (carrier, weather, nas, security, late_aircraft). Filtros opcionales: airline, origin, month (1-12), hour (0-23)."""
    # nas = National Airspace System. Devuelve JSON: cause, total_minutes, pct.
    filters = {"airline": airline, "origin": origin, "month": month, "hour": hour}
    params, min_flights = _params(**filters)
    sql = """
        WITH totals AS (
            SELECT
                SUM(carrier) AS carrier, SUM(weather) AS weather, SUM(nas) AS nas,
                SUM(security) AS security, SUM(late_aircraft) AS late_aircraft,
                SUM(n_flights) AS n
            FROM agg_cube
            WHERE """ + _FILTER_SQL + """
        ),
        grand AS (
            SELECT (carrier + weather + nas + security + late_aircraft) AS total
            FROM totals
            WHERE n >= $min_flights
        )
        SELECT
            'carrier'       AS cause, ROUND(carrier, 0)       AS total_minutes,
            ROUND(100.0 * carrier / total, 2)                 AS pct
        FROM totals, grand
        UNION ALL
        SELECT 'weather', ROUND(weather, 0), ROUND(100.0 * weather / total, 2)
        FROM totals, grand
        UNION ALL
        SELECT 'nas', ROUND(nas, 0), ROUND(100.0 * nas / total, 2)
        FROM totals, grand
        UNION ALL
        SELECT 'security', ROUND(security, 0), ROUND(100.0 * security / total, 2)
        FROM totals, grand
        UNION ALL
        SELECT 'late_aircraft', ROUND(late_aircraft, 0), ROUND(100.0 * late_aircraft / total, 2)
        FROM totals, grand
        ORDER BY pct DESC
    """
    rows = query(sql, {**params, "min_flights": min_flights})
    return _result(rows, filters)


@tool
def get_flight_historical_stats(
    airline: str,
    origin: str,
    destination: str,
    month: Optional[int] = None,
    scheduled_dep: Optional[str] = None,
) -> str:
    """
    Histórico de retrasos de un vuelo (aerolínea, ruta, mes y hora) o de
    toda la ruta de la aerolínea si faltan mes u hora.
    airline: código ("AA") o nombre. origin/destination: "Ciudad, ST" o IATA.
    month: 1-12. scheduled_dep: "HH:MM". Omite month/scheduled_dep si la
    consulta no los da.
    """
    # Datos factuales: retraso medio y causa dominante de vuelos parecidos.
    # La interpretación (disrupción, confianza) se calcula después en código.
    # Sin mes u hora agrega toda la ruta en vez de inventarlos (B15):
    # `scope` = "ruta"; con los cinco datos, "vuelo".
    # Devuelve JSON: scope, avg_dep_delay_min, avg_arr_delay_min,
    # pct_over_threshold, sample_size, dominant_delay_cause.
    # El agente ya entrega los argumentos normalizados (ver
    # sgida.tools.normalization); se vuelve a convertir aquí para que la
    # tool sea robusta también si se invoca directamente.
    month_n = parse_month(month) if month not in (None, "") else None
    dep_hour = parse_time(scheduled_dep) // 100 if scheduled_dep not in (None, "") else None
    scope = "vuelo" if month_n is not None and dep_hour is not None else "ruta"
    sql = """
        WITH base AS (
            SELECT
                DepDelayMinutes,
                ArrDelayMinutes,
                CarrierDelay,
                WeatherDelay,
                NASDelay,
                SecurityDelay,
                LateAircraftDelay
            FROM flights
            WHERE Marketing_Airline_Network = $airline
              AND OriginCityName            = $origin
              AND DestCityName              = $destination
              AND ($month IS NULL OR Month = $month)
              AND ($dep_hour IS NULL OR (CRSDepTime // 100) = $dep_hour)
              AND DepDelayMinutes IS NOT NULL
              AND ArrDelayMinutes IS NOT NULL
        ),
        causes AS (
            SELECT
                AVG(CarrierDelay)       AS carrier,
                AVG(WeatherDelay)       AS weather,
                AVG(NASDelay)           AS nas,
                AVG(SecurityDelay)      AS security,
                AVG(LateAircraftDelay)  AS late_aircraft
            FROM base
        )
        SELECT
            ROUND(AVG(b.DepDelayMinutes), 2)    AS avg_dep_delay_min,
            ROUND(AVG(b.ArrDelayMinutes), 2)    AS avg_arr_delay_min,
            ROUND(
                100.0 * SUM(CASE WHEN b.ArrDelayMinutes > $threshold
                                 THEN 1 ELSE 0 END) / COUNT(*), 2
            )                                   AS pct_over_threshold,
            COUNT(*)                            AS sample_size,
            (SELECT
                CASE
                    WHEN carrier >= weather AND carrier >= nas
                         AND carrier >= security AND carrier >= late_aircraft
                         THEN 'carrier'
                    WHEN weather >= carrier AND weather >= nas
                         AND weather >= security AND weather >= late_aircraft
                         THEN 'weather'
                    WHEN nas >= carrier AND nas >= weather
                         AND nas >= security AND nas >= late_aircraft
                         THEN 'nas'
                    WHEN late_aircraft >= carrier AND late_aircraft >= weather
                         AND late_aircraft >= nas AND late_aircraft >= security
                         THEN 'late_aircraft'
                    ELSE 'security'
                END
             FROM causes)                       AS dominant_delay_cause
        FROM base b
    """
    rows = query(sql, {
        "airline": airline,
        "origin": origin,
        "destination": destination,
        "month": month_n,
        "dep_hour": dep_hour,
        "threshold": Settings.DELAY_THRESHOLD_MINUTES,
    })
    if not rows or rows[0]["sample_size"] == 0:
        return json.dumps({
            "error": "Sin datos históricos suficientes para esta combinación.",
            "scope": scope,
            "avg_dep_delay_min": None,
            "avg_arr_delay_min": None,
            "pct_over_threshold": None,
            "sample_size": 0,
            "dominant_delay_cause": "unknown",
        }, ensure_ascii=False)
    return json.dumps({"scope": scope, **rows[0]}, ensure_ascii=False)


@tool
def get_cascade_risk_context(
    origin: str,
    month: int,
    dep_hour: int,
    delay_minutes: float,
) -> str:
    """
    Devuelve contexto histórico sobre vuelos con exposición a efecto cascada.

    Datos puramente descriptivos (sin interpretación de riesgo): vuelos que
    salen del mismo aeropuerto en las 2 horas siguientes, operados por la
    misma aerolínea, que históricamente se han visto afectados por retrasos
    de aeronave tardía (LateAircraftDelay).

    Args:
        origin:        Ciudad del aeropuerto afectado (ej. "Chicago, IL").
        month:         Mes del vuelo de referencia (1-12), para filtrar
                       histórico de la misma temporada.
        dep_hour:      Hora de salida del vuelo de referencia (0-23).
        delay_minutes: Minutos de retraso del vuelo de referencia.

    Returns:
        JSON con lista de vuelos: destination, airline,
        scheduled_dep, avg_late_aircraft_delay_min, total_flights.
    """
    window_start = dep_hour
    window_end = min(dep_hour + 2, 23)

    sql = """
        SELECT
            DestCityName                                AS destination,
            Marketing_Airline_Network                   AS airline,
            CRSDepTime                                  AS scheduled_dep,
            ROUND(AVG(LateAircraftDelay), 2)            AS avg_late_aircraft_delay_min,
            COUNT(*)                                     AS total_flights
        FROM flights
        WHERE OriginCityName = $origin
          AND Month          = $month
          AND (CRSDepTime // 100) BETWEEN $window_start AND $window_end
          AND LateAircraftDelay > 0
        GROUP BY DestCityName, Marketing_Airline_Network, CRSDepTime
        HAVING COUNT(*) > 20
        ORDER BY avg_late_aircraft_delay_min DESC
        LIMIT 10
    """
    return json.dumps(query(sql, {
        "origin": origin,
        "month": month,
        "window_start": window_start,
        "window_end": window_end,
    }), ensure_ascii=False)


# ---------------------------------------------------------------------------
# Lista exportada para registrar en el agente
# ---------------------------------------------------------------------------

# Patrones generales, sin vuelo concreto.
EXPLORATORY_TOOLS = [
    get_top_delay_airports,
    get_top_delay_airlines,
    get_top_delay_routes,
    get_delay_by_month,
    get_delay_by_hour,
    get_delay_causes_breakdown,
]
# Un vuelo o ruta concretos.
FLIGHT_TOOLS = [
    get_flight_historical_stats,
]
# Todas las que ve el LLM si no se sabe la intención (evolutivo
# B11-supervisor-hibrido: con intención "general" solo ve EXPLORATORY_TOOLS).
ANALYTICAL_TOOLS = EXPLORATORY_TOOLS + FLIGHT_TOOLS
# Tools que el analítico ejecuta en código, sin que las vea el LLM
# (B16-reducir-tokens): el contexto de cascada se pide siempre que hay un
# vuelo concreto (`_ensure_cascade_risk_context`), así que ofrecerla al
# LLM solo costaba ~330 tokens por turno.
CODE_ONLY_TOOLS = [
    get_cascade_risk_context,
]