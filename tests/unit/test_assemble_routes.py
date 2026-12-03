"""
Etiquetas de ruta y varias rutas en AnalyticsResult (B16, consultas
encadenadas).
"""

from __future__ import annotations

import json

from sgida.agents.analytical_agent import _assemble_analytics_result

STATS = "get_flight_historical_stats"
TVC = {"airline": "DL", "origin": "Traverse City, MI", "destination": "Newark, NJ"}
AUS = {"airline": "DL", "origin": "Austin, TX", "destination": "Honolulu, HI"}


def _ruta(sample_size: int, **extra) -> str:
    return json.dumps({"scope": "ruta", "sample_size": sample_size, **extra})


def test_stats_llevan_aerolinea_y_ruta():
    result = _assemble_analytics_result([(STATS, AUS, _ruta(120, avg_delay=14.2))])
    stats = result["route_historical_stats"]
    assert stats["airline"] == "DL" and stats["origin"] == "Austin, TX"
    assert stats["destination"] == "Honolulu, HI" and stats["avg_delay"] == 14.2
    assert "other_route_stats" not in result


def test_varias_rutas_se_conservan_todas():
    result = _assemble_analytics_result([
        (STATS, TVC, _ruta(0, error="Sin datos históricos suficientes")),
        (STATS, AUS, _ruta(120)),
    ])
    assert result["route_historical_stats"]["origin"] == "Austin, TX"
    [anterior] = result["other_route_stats"]
    assert anterior["origin"] == "Traverse City, MI" and "error" in anterior


def test_vuelo_concreto_lleva_etiquetas_y_no_va_a_rutas():
    args = {**AUS, "month": 3, "scheduled_dep": "14:00"}
    out = json.dumps({"scope": "vuelo", "sample_size": 40})
    result = _assemble_analytics_result([(STATS, args, out)])
    assert result["flight_historical_stats"]["month"] == 3
    assert "route_historical_stats" not in result
