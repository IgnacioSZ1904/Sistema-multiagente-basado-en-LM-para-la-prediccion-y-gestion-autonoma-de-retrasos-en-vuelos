"""
tests/unit/test_exploratory_filters.py
======================================
Filtros de las tools exploratorias (evolutivo B23-filtros-tools-exploratorias),
sobre la BD de prueba (`tests/conftest.py`). Se comprueba que `agg_cube`
reproduce las tablas `agg_*` de B4, que cada filtro restringe los datos,
el mínimo de vuelos y la normalización de los filtros.
"""

from __future__ import annotations

import json

import pytest

from sgida.agents.analytical_agent import _assemble_analytics_result
from sgida.config.db import query
from sgida.tools.analytical_tools import (
    MIN_FLIGHTS,
    _params,
    get_delay_by_hour,
    get_delay_by_month,
    get_delay_causes_breakdown,
    get_top_delay_airlines,
    get_top_delay_airports,
    get_top_delay_routes,
)
from sgida.tools.normalization import (
    EXPLORATORY_FILTERS,
    NormalizationError,
    normalize_tool_args,
    parse_hour,
)


def _run(tool, **args):
    return json.loads(tool.invoke(args))


# --- Equivalencia sin filtros con las agg_* de B4 ---------------------------

@pytest.mark.requires_db
class TestSinFiltrosIgualQueB4:
    def test_aeropuertos(self):
        expected = query("""
            SELECT origin, ROUND(dep_delay_sum / n_flights, 2) AS avg_dep_delay_min,
                   n_flights AS total_flights,
                   ROUND(100.0 * n_delayed / n_flights, 2) AS pct_delayed
            FROM agg_airport WHERE n_flights > 100
            ORDER BY avg_dep_delay_min DESC LIMIT 10""")
        assert _run(get_top_delay_airports) == json.loads(json.dumps(expected))

    def test_aerolineas(self):
        expected = query("""
            SELECT airline, ROUND(arr_delay_sum / n_flights, 2) AS avg_arr_delay_min,
                   n_flights AS total_flights,
                   ROUND(100.0 * n_delayed / n_flights, 2) AS pct_delayed
            FROM agg_airline WHERE n_flights > 100
            ORDER BY avg_arr_delay_min DESC LIMIT 10""")
        assert _run(get_top_delay_airlines) == json.loads(json.dumps(expected))

    def test_rutas(self):
        expected = query("""
            SELECT origin, destination, ROUND(arr_delay_sum / n_arr, 2) AS avg_arr_delay_min,
                   n_arr AS total_flights
            FROM agg_route WHERE n_arr > 100
            ORDER BY avg_arr_delay_min DESC LIMIT 10""")
        assert _run(get_top_delay_routes) == json.loads(json.dumps(expected))

    def test_por_mes(self):
        expected = query("""
            SELECT month, ROUND(arr_delay_sum / n_flights, 2) AS avg_arr_delay_min,
                   n_flights AS total_flights
            FROM agg_month ORDER BY month""")
        assert _run(get_delay_by_month) == json.loads(json.dumps(expected))

    def test_por_hora(self):
        expected = query("""
            SELECT hour, ROUND(dep_delay_sum / n_flights, 2) AS avg_dep_delay_min,
                   n_flights AS total_flights
            FROM agg_hour ORDER BY hour""")
        assert _run(get_delay_by_hour) == json.loads(json.dumps(expected))

    def test_causas(self):
        totals = query("SELECT * FROM agg_causes")[0]
        got = {r["cause"]: r["total_minutes"] for r in _run(get_delay_causes_breakdown)}
        assert got == {k: round(v) for k, v in totals.items()}


# --- Cada filtro restringe los datos -----------------------------------------

@pytest.mark.requires_db
class TestFiltros:
    def test_aerolinea_y_mes_en_por_mes(self):
        rows = _run(get_delay_by_month, airline="UA")
        total = query("SELECT COUNT(ArrDelayMinutes) AS n FROM flights "
                      "WHERE Marketing_Airline_Network = 'UA'")[0]["n"]
        assert sum(r["total_flights"] for r in rows) <= total
        assert all(r["total_flights"] >= MIN_FLIGHTS for r in rows)

    def test_origen_en_por_hora(self):
        rows = _run(get_delay_by_hour, origin="Chicago, IL")
        n = query("SELECT COUNT(DepDelayMinutes) AS n FROM flights "
                  "WHERE OriginCityName = 'Chicago, IL' AND CRSDepTime BETWEEN 0 AND 2359")[0]["n"]
        assert rows and sum(r["total_flights"] for r in rows) <= n

    def test_mes_en_top_aerolineas(self):
        rows = _run(get_top_delay_airlines, month=3)
        n = query("SELECT Marketing_Airline_Network AS a, COUNT(ArrDelayMinutes) AS n "
                  "FROM flights WHERE Month = 3 GROUP BY 1")
        by_airline = {r["a"]: r["n"] for r in n}
        assert rows and all(r["total_flights"] == by_airline[r["airline"]] for r in rows)

    def test_hora_en_top_aeropuertos(self):
        rows = _run(get_top_delay_airports, hour=8)
        n = query("SELECT OriginCityName AS o, COUNT(DepDelayMinutes) AS n FROM flights "
                  "WHERE CRSDepTime BETWEEN 800 AND 859 GROUP BY 1")
        by_origin = {r["o"]: r["n"] for r in n}
        assert all(r["total_flights"] == by_origin[r["origin"]] for r in rows)

    def test_rutas_con_filtro_usan_minimo_de_10(self):
        rows = _run(get_top_delay_routes, airline="UA", limit=50)
        assert rows and min(r["total_flights"] for r in rows) >= MIN_FLIGHTS

    def test_causas_con_filtro(self):
        rows = _run(get_delay_causes_breakdown, airline="UA", month=3)
        assert {r["cause"] for r in rows} == {"carrier", "weather", "nas", "security", "late_aircraft"}

    def test_sin_datos_suficientes_devuelve_error(self):
        data = _run(get_delay_by_month, airline="UA", origin="Ciudad Inexistente, XX")
        assert "Sin datos suficientes" in data["error"]

    def test_causas_sin_datos_devuelve_error(self):
        data = _run(get_delay_causes_breakdown, origin="Ciudad Inexistente, XX")
        assert "error" in data


def test_params_pone_a_null_lo_que_no_se_filtra():
    assert _params(airline=None, month="") == (
        {"airline": None, "origin": None, "month": None, "hour": None}, 1)
    params, min_flights = _params(airline="UA")
    assert params["airline"] == "UA" and min_flights == MIN_FLIGHTS


# --- Normalización de los filtros --------------------------------------------

class TestParseHour:
    @pytest.mark.parametrize("value,hour", [(14, 14), ("14", 14), ("14:00", 14), ("2 PM", 14), (0, 0)])
    def test_formatos(self, value, hour):
        assert parse_hour(value) == hour

    @pytest.mark.parametrize("value", [24, -1, True])
    def test_fuera_de_rango(self, value):
        with pytest.raises(NormalizationError):
            parse_hour(value)


@pytest.mark.requires_db
class TestNormalizarFiltros:
    def test_normaliza_y_quita_nulos(self):
        args, notes = normalize_tool_args(
            "get_delay_by_month", {"airline": "United", "origin": None, "hour": "8 AM"}, "",
        )
        assert args == {"airline": "UA", "hour": 8}
        assert notes

    def test_no_exige_que_el_valor_aparezca_en_la_consulta(self):
        # Encadenada: «la peor aerolínea» → UA, que no está en el texto.
        args, _ = normalize_tool_args(
            "get_delay_by_month", {"airline": "UA"}, "¿qué aerolínea va peor y qué tal en diciembre?",
        )
        assert args == {"airline": "UA"}

    def test_mes_en_texto(self):
        args, _ = normalize_tool_args("get_top_delay_airlines", {"month": "diciembre"}, "")
        assert args == {"month": 12}

    def test_filtro_no_admitido_da_error_con_los_admitidos(self):
        # Prueba manual de B23: get_delay_by_month(month=12) para «B6 en diciembre».
        with pytest.raises(NormalizationError) as exc:
            normalize_tool_args("get_delay_by_month", {"month": 12}, "")
        assert "airline, origin, hour" in str(exc.value)

    def test_aerolinea_inexistente_da_error(self):
        with pytest.raises(NormalizationError):
            normalize_tool_args("get_delay_by_month", {"airline": "ZZ"}, "")

    def test_todas_las_exploratorias_tienen_filtros(self):
        assert len(EXPLORATORY_FILTERS) == 6


# --- Ensamblado (P5A) ---------------------------------------------------------

def test_llamadas_con_filtros_van_a_filtered_results():
    rows = json.dumps([{"airline": "B6", "avg_arr_delay_min": 23.0}])
    by_month = json.dumps([{"month": 12, "avg_arr_delay_min": 31.2}])
    result = _assemble_analytics_result([
        ("get_top_delay_airlines", {"limit": 5}, rows),
        ("get_delay_by_month", {"airline": "B6"}, by_month),
        ("get_delay_by_month", {"airline": "WN"}, by_month),
    ])
    assert result["top_delay_airlines"][0]["airline"] == "B6"
    assert "delay_by_month" not in result
    assert [r["filters"] for r in result["filtered_results"]] == [{"airline": "B6"}, {"airline": "WN"}]
    assert result["filtered_results"][0]["tool"] == "get_delay_by_month"
    assert result["filtered_results"][0]["result"][0]["month"] == 12


def test_sin_filtros_no_crea_filtered_results():
    result = _assemble_analytics_result([("get_delay_by_month", {}, "[]")])
    assert result["delay_by_month"] == [] and "filtered_results" not in result
