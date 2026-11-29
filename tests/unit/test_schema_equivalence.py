"""
tests/unit/test_schema_equivalence.py
=====================================
Garantías del evolutivo B4-datos-vista-agregados:

1. Equivalencia: cada tool que lee una tabla `agg_*` devuelve lo mismo
   que la consulta original sobre `flights` (la de antes de B4), sobre la
   muestra de `tests/fixtures`. Si alguien cambia un agregado y altera
   un valor (redondeo, nulos, umbral), este test falla.
2. `src/sgida/config/db.py`: conexión compartida, un cursor por consulta (uso
   seguro desde varios hilos) y aviso si la BD no corresponde al umbral
   configurado o es anterior a B4.

Los empates en ORDER BY no tienen orden garantizado (ni antes ni ahora),
así que las listas se comparan sin tener en cuenta el orden.
"""

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor

import duckdb
import pytest

from sgida.agents.analytical_agent import _lookup_route_distance
from sgida.api.services import routes_service
from sgida.config import db
from sgida.config.settings import Settings
from sgida.tools.analytical_tools import (
    get_delay_by_hour,
    get_delay_by_month,
    get_delay_causes_breakdown,
    get_top_delay_airlines,
    get_top_delay_airports,
    get_top_delay_routes,
)

pytestmark = pytest.mark.requires_db

ALL = 10_000  # límite mayor que cualquier número de grupos de la muestra

# Consultas tal y como estaban antes de B4 (src/sgida/tools/analytical_tools.py).
ORIGINAL = {
    "airports": """
        SELECT OriginCityName AS origin,
               ROUND(AVG(DepDelayMinutes), 2) AS avg_dep_delay_min,
               COUNT(*) AS total_flights,
               ROUND(100.0 * SUM(CASE WHEN DepDelayMinutes > $threshold
                                      THEN 1 ELSE 0 END) / COUNT(*), 2) AS pct_delayed
        FROM flights WHERE DepDelayMinutes IS NOT NULL
        GROUP BY OriginCityName
    """,
    "airlines": """
        SELECT Marketing_Airline_Network AS airline,
               ROUND(AVG(ArrDelayMinutes), 2) AS avg_arr_delay_min,
               COUNT(*) AS total_flights,
               ROUND(100.0 * SUM(CASE WHEN ArrDelayMinutes > $threshold
                                      THEN 1 ELSE 0 END) / COUNT(*), 2) AS pct_delayed
        FROM flights WHERE ArrDelayMinutes IS NOT NULL
        GROUP BY Marketing_Airline_Network
    """,
    "routes": """
        SELECT OriginCityName AS origin, DestCityName AS destination,
               ROUND(AVG(ArrDelayMinutes), 2) AS avg_arr_delay_min,
               COUNT(*) AS total_flights
        FROM flights WHERE ArrDelayMinutes IS NOT NULL
        GROUP BY OriginCityName, DestCityName
        HAVING COUNT(*) > 100
    """,
    "month": """
        SELECT Month AS month, ROUND(AVG(ArrDelayMinutes), 2) AS avg_arr_delay_min,
               COUNT(*) AS total_flights
        FROM flights WHERE ArrDelayMinutes IS NOT NULL
        GROUP BY Month
    """,
    "hour": """
        SELECT (CRSDepTime // 100) AS hour,
               ROUND(AVG(DepDelayMinutes), 2) AS avg_dep_delay_min,
               COUNT(*) AS total_flights
        FROM flights
        WHERE DepDelayMinutes IS NOT NULL AND CRSDepTime IS NOT NULL
          AND CRSDepTime BETWEEN 0 AND 2359
        GROUP BY hour
    """,
    "causes": """
        SELECT SUM(CarrierDelay) AS carrier, SUM(WeatherDelay) AS weather,
               SUM(NASDelay) AS nas, SUM(SecurityDelay) AS security,
               SUM(LateAircraftDelay) AS late_aircraft
        FROM flights
    """,
}


def _original(name: str) -> list[dict]:
    sql = ORIGINAL[name]
    params = {"threshold": Settings.DELAY_THRESHOLD_MINUTES} if "$threshold" in sql else {}
    return db.query(sql, params)


def _same_rows(a: list[dict], b: list[dict]) -> bool:
    key = lambda rows: sorted(json.dumps(r, sort_keys=True) for r in rows)  # noqa: E731
    return key(a) == key(b)


# ---------------------------------------------------------------------------
# 1. Equivalencia de los agregados
# ---------------------------------------------------------------------------

class TestAggregatesMatchOriginalQueries:
    @pytest.mark.parametrize(
        "tool, name",
        [
            (get_top_delay_airports, "airports"),
            (get_top_delay_airlines, "airlines"),
            (get_top_delay_routes, "routes"),
        ],
    )
    def test_top_n_tools(self, tool, name):
        result = json.loads(tool.invoke({"limit": ALL}))
        assert result, "la muestra debería producir filas"
        assert _same_rows(result, _original(name))

    @pytest.mark.parametrize(
        "tool, name",
        [(get_delay_by_month, "month"), (get_delay_by_hour, "hour")],
    )
    def test_grouped_tools(self, tool, name):
        result = json.loads(tool.invoke({}))
        assert result
        assert _same_rows(result, _original(name))

    def test_top_n_respects_limit_and_order(self):
        result = json.loads(get_top_delay_airports.invoke({"limit": 3}))
        expected = sorted(
            (r["avg_dep_delay_min"] for r in _original("airports")), reverse=True
        )[:3]
        assert [r["avg_dep_delay_min"] for r in result] == expected

    def test_causes_breakdown(self):
        totals = _original("causes")[0]
        grand = sum(totals.values())
        result = {r["cause"]: r for r in json.loads(get_delay_causes_breakdown.invoke({}))}
        assert set(result) == set(totals)
        for cause, minutes in totals.items():
            assert result[cause]["total_minutes"] == round(minutes)
            assert result[cause]["pct"] == round(100.0 * minutes / grand, 2)

    def test_route_distance(self):
        row = db.query(
            "SELECT AVG(Distance) AS d FROM flights "
            "WHERE OriginCityName = $o AND DestCityName = $d AND Distance IS NOT NULL",
            {"o": "Chicago, IL", "d": "Denver, CO"},
        )[0]
        assert _lookup_route_distance("Chicago, IL", "Denver, CO") == pytest.approx(row["d"])

    def test_route_distance_unknown_route(self):
        assert _lookup_route_distance("Nowhere, XX", "Denver, CO") is None

    def test_routes_catalog(self):
        rows = db.query(
            "SELECT DISTINCT OriginCityName AS o, DestCityName AS d FROM flights "
            "WHERE OriginCityName IS NOT NULL AND DestCityName IS NOT NULL"
        )
        expected: dict[str, list[str]] = {}
        for r in rows:
            expected.setdefault(r["o"], []).append(r["d"])
        routes = routes_service._load_routes()["routes"]
        assert routes == {o: sorted(d) for o, d in expected.items()}

    def test_flights_is_a_view_not_a_copy(self):
        kind = db.query(
            "SELECT table_type FROM information_schema.tables WHERE table_name = 'flights'"
        )[0]["table_type"]
        assert kind == "VIEW"


# ---------------------------------------------------------------------------
# 2. src/sgida/config/db.py
# ---------------------------------------------------------------------------

class TestDbModule:
    @pytest.fixture(autouse=True)
    def _close_connections(self):
        yield
        db.close_all()  # no dejar abiertas las BD temporales de estos tests

    def test_connection_is_shared(self):
        assert db.get_connection() is db.get_connection()

    def test_concurrent_queries_from_threads(self):
        """Un cursor por consulta: 8 hilos a la vez no se pisan."""
        sql = "SELECT COUNT(*) AS n FROM flights WHERE Month = $m"
        expected = {m: db.query(sql, {"m": m})[0]["n"] for m in range(1, 13)}
        with ThreadPoolExecutor(max_workers=8) as pool:
            got = dict(zip(
                range(1, 13),
                pool.map(lambda m: db.query(sql, {"m": m})[0]["n"], range(1, 13)),
            ))
        assert got == expected

    def test_warns_if_threshold_differs(self, tmp_path, monkeypatch, caplog):
        path = tmp_path / "t.duckdb"
        with duckdb.connect(str(path)) as con:
            con.execute("CREATE TABLE schema_meta (key VARCHAR, value VARCHAR)")
            con.execute("INSERT INTO schema_meta VALUES ('delay_threshold_minutes', '30')")
        monkeypatch.setattr(Settings, "DELAY_THRESHOLD_MINUTES", 15)
        with caplog.at_level(logging.WARNING, logger="sgida.config.db"):
            db.get_connection(str(path))
        assert "umbral de 30 min" in caplog.text

    def test_warns_if_schema_is_older_than_b4(self, tmp_path, caplog):
        path = tmp_path / "old.duckdb"
        with duckdb.connect(str(path)) as con:
            con.execute("CREATE TABLE flights (x INTEGER)")
        with caplog.at_level(logging.WARNING, logger="sgida.config.db"):
            db.get_connection(str(path))
        assert "schema_meta" in caplog.text

    def test_no_warning_for_matching_schema(self, caplog):
        db.close_all()
        with caplog.at_level(logging.WARNING, logger="sgida.config.db"):
            db.get_connection()
        assert caplog.text == ""
