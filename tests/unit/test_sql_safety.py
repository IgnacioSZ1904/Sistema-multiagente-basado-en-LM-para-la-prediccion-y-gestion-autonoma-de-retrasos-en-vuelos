"""
tests/unit/test_sql_safety.py
=============================
Tests de seguridad SQL de las tools (evolutivo B1-sql-parametrizado).

Dos tipos de test:

1. Estático (sin base de datos): analiza el código fuente de `tools/`
   con `ast` y falla si encuentra una f-string que contenga SQL. Es la
   red de seguridad para que nadie vuelva a interpolar valores en una
   consulta. Funciona en CI aunque no exista la base de datos.

2. Contra la base de datos real (`requires_db`): comprueba que un
   valor con apóstrofo no rompe la consulta y que un intento de
   inyección se trata como texto literal (no devuelve datos de otras
   rutas).
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from sgida.tools.analytical_tools import get_cascade_risk_context, get_flight_historical_stats
from sgida.tools.disruption_tools import (
    estimate_affected_passengers,
    find_alternative_flights,
    get_airport_ground_activity,
)

TOOLS_DIR = Path(__file__).resolve().parents[2] / "src" / "sgida" / "tools"
SQL_KEYWORDS = ("SELECT", "FROM", "WHERE")

APOSTROPHE_CITY = "Martha's Vineyard, MA"
INJECTION = "x' OR '1'='1"


# ---------------------------------------------------------------------------
# 1. Test estático (sin base de datos)
# ---------------------------------------------------------------------------

def _fstrings_with_sql(path: Path) -> list[int]:
    """Devuelve las líneas de `path` con una f-string que contiene SQL."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            literal = "".join(
                part.value for part in node.values
                if isinstance(part, ast.Constant) and isinstance(part.value, str)
            ).upper()
            if any(keyword in literal for keyword in SQL_KEYWORDS):
                lines.append(node.lineno)
    return lines


def test_no_sql_built_with_fstrings_in_tools():
    offenders = {
        path.name: lines
        for path in sorted(TOOLS_DIR.glob("*.py"))
        if (lines := _fstrings_with_sql(path))
    }
    assert not offenders, (
        "SQL construido con f-strings (usa marcadores $nombre y params): "
        f"{offenders}"
    )


# ---------------------------------------------------------------------------
# 2. Tests contra la base de datos real
# ---------------------------------------------------------------------------

@pytest.mark.requires_db
class TestApostropheDoesNotBreakQueries:
    """Un apóstrofo en un valor de texto no debe provocar error de SQL."""

    def test_flight_historical_stats(self):
        result = json.loads(get_flight_historical_stats.invoke({
            "airline": "AA", "origin": APOSTROPHE_CITY, "destination": "Boston, MA",
            "month": 7, "scheduled_dep": "09:00",
        }))
        assert "sample_size" in result

    def test_cascade_risk_context(self):
        result = json.loads(get_cascade_risk_context.invoke({
            "origin": APOSTROPHE_CITY, "month": 7, "dep_hour": 9, "delay_minutes": 30.0,
        }))
        assert isinstance(result, list)

    def test_find_alternative_flights(self):
        result = json.loads(find_alternative_flights.invoke({
            "origin": APOSTROPHE_CITY, "destination": "Boston, MA",
            "scheduled_dep": 900, "exclude_airline": "B'6",
        }))
        assert isinstance(result, list)

    def test_estimate_affected_passengers(self):
        result = json.loads(estimate_affected_passengers.invoke({
            "airline": "AA", "origin": APOSTROPHE_CITY, "destination": "Boston, MA", "month": 7,
        }))
        assert "total_historical_flights" in result

    def test_airport_ground_activity(self):
        result = json.loads(get_airport_ground_activity.invoke({
            "origin": APOSTROPHE_CITY, "scheduled_dep": 900,
        }))
        assert result["hour"] == 9


@pytest.mark.requires_db
class TestInjectionIsTreatedAsLiteralText:
    """`x' OR '1'='1` debe buscarse como nombre de ciudad, no ejecutarse."""

    def test_flight_historical_stats(self):
        result = json.loads(get_flight_historical_stats.invoke({
            "airline": "AA", "origin": INJECTION, "destination": "Boston, MA",
            "month": 7, "scheduled_dep": "09:00",
        }))
        assert result["sample_size"] == 0

    def test_cascade_risk_context(self):
        result = json.loads(get_cascade_risk_context.invoke({
            "origin": INJECTION, "month": 7, "dep_hour": 9, "delay_minutes": 30.0,
        }))
        assert result == []

    def test_find_alternative_flights(self):
        result = json.loads(find_alternative_flights.invoke({
            "origin": INJECTION, "destination": INJECTION, "scheduled_dep": 900,
        }))
        assert result == []

    def test_estimate_affected_passengers(self):
        result = json.loads(estimate_affected_passengers.invoke({
            "airline": INJECTION, "origin": INJECTION, "destination": INJECTION, "month": 7,
        }))
        assert result["total_historical_flights"] == 0

    def test_airport_ground_activity(self):
        result = json.loads(get_airport_ground_activity.invoke({
            "origin": INJECTION, "scheduled_dep": 900,
        }))
        assert result["avg_taxi_out_min"] is None
