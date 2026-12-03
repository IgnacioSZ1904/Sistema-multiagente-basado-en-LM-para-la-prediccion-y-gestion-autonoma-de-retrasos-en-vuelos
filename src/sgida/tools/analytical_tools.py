"""
src/sgida/tools/analytical_tools.py
===================================
Herramientas LangChain del agente analítico.

Cada función está decorada con @tool para que LangChain pueda
invocarla de forma autónoma. Todas devuelven JSON serializable.

Desde B4-datos-vista-agregados:
  - Las consultas generales (top aeropuertos/aerolíneas/rutas, por mes,
    por hora y causas) leen tablas `agg_*` precalculadas, de una fila
    por grupo. Las construye `src/sgida/pipeline/ingestion.py::build_schema`.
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
# Herramientas
# ---------------------------------------------------------------------------

@tool
def get_top_delay_airports(limit: int = 10) -> str:
    """
    Devuelve los aeropuertos de origen con mayor retraso medio en salida.

    Args:
        limit: Número de aeropuertos a devolver (por defecto 10).

    Returns:
        JSON con campos: origin, avg_dep_delay_min, total_flights, pct_delayed.
    """
    sql = """
        SELECT
            origin,
            ROUND(dep_delay_sum / n_flights, 2)             AS avg_dep_delay_min,
            n_flights                                       AS total_flights,
            ROUND(100.0 * n_delayed / n_flights, 2)         AS pct_delayed
        FROM agg_airport
        ORDER BY avg_dep_delay_min DESC
        LIMIT $limit
    """
    return json.dumps(query(sql, {"limit": limit}), ensure_ascii=False)


@tool
def get_top_delay_airlines(limit: int = 10) -> str:
    """
    Devuelve las aerolíneas con mayor retraso medio en llegada.

    Args:
        limit: Número de aerolíneas a devolver (por defecto 10).

    Returns:
        JSON con campos: airline, avg_arr_delay_min, total_flights, pct_delayed.
    """
    sql = """
        SELECT
            airline,
            ROUND(arr_delay_sum / n_flights, 2)             AS avg_arr_delay_min,
            n_flights                                       AS total_flights,
            ROUND(100.0 * n_delayed / n_flights, 2)         AS pct_delayed
        FROM agg_airline
        ORDER BY avg_arr_delay_min DESC
        LIMIT $limit
    """
    return json.dumps(query(sql, {"limit": limit}), ensure_ascii=False)


@tool
def get_top_delay_routes(limit: int = 10) -> str:
    """
    Devuelve las rutas origen-destino con mayor retraso medio en llegada.

    Args:
        limit: Número de rutas a devolver (por defecto 10).

    Returns:
        JSON con campos: origin, destination, avg_arr_delay_min, total_flights.
    """
    sql = """
        SELECT
            origin,
            destination,
            ROUND(arr_delay_sum / n_arr, 2)                 AS avg_arr_delay_min,
            n_arr                                           AS total_flights
        FROM agg_route
        WHERE n_arr > 100
        ORDER BY avg_arr_delay_min DESC
        LIMIT $limit
    """
    return json.dumps(query(sql, {"limit": limit}), ensure_ascii=False)


@tool
def get_delay_by_month() -> str:
    """
    Devuelve el retraso medio en llegada agrupado por mes (1-12).

    Returns:
        JSON con campos: month, avg_arr_delay_min, total_flights.
    """
    sql = """
        SELECT
            month,
            ROUND(arr_delay_sum / n_flights, 2)             AS avg_arr_delay_min,
            n_flights                                       AS total_flights
        FROM agg_month
        ORDER BY month
    """
    return json.dumps(query(sql), ensure_ascii=False)


@tool
def get_delay_by_hour() -> str:
    """
    Devuelve el retraso medio en salida agrupado por franja horaria (0-23).

    La hora se extrae de CRSDepTime (formato HHMM, ej. 830 → hora 8).

    Returns:
        JSON con campos: hour, avg_dep_delay_min, total_flights.
    """
    sql = """
        SELECT
            hour,
            ROUND(dep_delay_sum / n_flights, 2)             AS avg_dep_delay_min,
            n_flights                                       AS total_flights
        FROM agg_hour
        ORDER BY hour
    """
    return json.dumps(query(sql), ensure_ascii=False)


@tool
def get_delay_causes_breakdown() -> str:
    """
    Devuelve el porcentaje de minutos de retraso atribuido a cada causa.

    Causas: carrier, weather, nas (National Airspace System),
            security, late_aircraft.

    Returns:
        JSON con campos: cause, total_minutes, pct.
    """
    sql = """
        WITH totals AS (
            SELECT carrier, weather, nas, security, late_aircraft
            FROM agg_causes
        ),
        grand AS (
            SELECT (carrier + weather + nas + security + late_aircraft) AS total
            FROM totals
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
    return json.dumps(query(sql), ensure_ascii=False)


@tool
def get_flight_historical_stats(
    airline: str,
    origin: str,
    destination: str,
    month: Optional[int] = None,
    scheduled_dep: Optional[str] = None,
) -> str:
    """
    Devuelve estadísticas históricas agregadas para un vuelo concreto.

    Datos puramente factuales (sin interpretación): retraso medio histórico
    y causa dominante para vuelos con las mismas características (aerolínea,
    ruta, mes y franja horaria similar). La interpretación (si constituye
    una disrupción, nivel de confianza, etc.) se calcula después, de forma
    determinista, a partir de estos hechos.

    Si faltan `month` o `scheduled_dep` (la consulta no los da), agrega
    toda la ruta de esa aerolínea en lugar de inventarlos (evolutivo
    B15-normalizar-entradas): `scope` vale "ruta" en ese caso y "vuelo"
    cuando están los cinco datos.

    Args:
        airline:       Código de aerolínea (ej. "AA") o nombre ("American Airlines").
        origin:        Ciudad de origen en formato "Ciudad, ST" (ej. "New York, NY")
                       o código IATA (ej. "JFK").
        destination:   Ciudad de destino, mismo formato que origin.
        month:         Mes del vuelo (1-12). Omitir si la consulta no lo indica.
        scheduled_dep: Hora de salida programada "HH:MM" (ej. "08:30").
                       Omitir si la consulta no la indica.

    Returns:
        JSON con campos: scope, avg_dep_delay_min, avg_arr_delay_min,
        pct_over_threshold, sample_size, dominant_delay_cause.
    """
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
    get_cascade_risk_context,
]
# Todas: las que ve el analítico si no se sabe la intención (evolutivo
# B11-supervisor-hibrido: con intención "general" solo ve EXPLORATORY_TOOLS).
ANALYTICAL_TOOLS = EXPLORATORY_TOOLS + FLIGHT_TOOLS