"""
tests/unit/test_normalization.py
================================
Normalizadores de argumentos de tools (evolutivo B15-normalizar-entradas).

Los catálogos se inyectan para que los tests sean puros. Los casos
«reales» son los errores observados en los runs de B10 (gpt-oss-20b y
qwen3:1.7b): SW, JB, JL, AM, FR, DFW, FLL, Dallas, 130, 5, 23, 180, 120, 0.
"""

from __future__ import annotations

import pytest

from sgida.tools.normalization import (
    NormalizationError,
    format_hhmm,
    grounded_in_query,
    looks_chained,
    normalize_airline,
    normalize_city,
    parse_month,
    parse_time,
)
from sgida.tools import normalization

AIRLINES = {"AA", "AS", "B6", "DL", "F9", "G4", "HA", "NK", "UA", "WN"}
CITIES = [
    "Dallas, TX", "Dallas/Fort Worth, TX", "Fort Lauderdale, FL", "Chicago, IL",
    "New York, NY", "Newark, NJ", "San Juan, PR", "Miami, FL", "Denver, CO",
    "Columbus, OH", "Columbus, GA", "Long Beach, CA",
]
IATA = {
    "DFW": "Dallas/Fort Worth, TX", "DAL": "Dallas, TX", "FLL": "Fort Lauderdale, FL",
    "ORD": "Chicago, IL", "MDW": "Chicago, IL", "SJU": "San Juan, PR", "MIA": "Miami, FL",
    "BGR": "Bangor, ME",
}


# --------------------------------------------------------------------------- aerolínea

@pytest.mark.parametrize("value, expected", [
    ("WN", "WN"), ("wn", "WN"), (" ua ", "UA"),
    ("Southwest", "WN"), ("Southwest Airlines", "WN"), ("JetBlue Airways", "B6"),
    ("jet blue", "B6"), ("Delta Air Lines Inc.", "DL"), ("american airlines", "AA"),
    # Alias erróneos inequívocos (P3B), vistos en B10
    ("SW", "WN"), ("JB", "B6"), ("FR", "F9"),
])
def test_normalize_airline_ok(value, expected):
    assert normalize_airline(value, AIRLINES) == expected


@pytest.mark.parametrize("value", ["AM", "JL", "XX", "Ryanair", "", None, 7])
def test_normalize_airline_rechaza_sin_adivinar(value):
    with pytest.raises(NormalizationError) as exc:
        normalize_airline(value, AIRLINES)
    assert exc.value.field == "airline"
    assert "WN (Southwest Airlines)" in exc.value.suggestions


def test_normalize_airline_sugiere_la_mas_parecida():
    with pytest.raises(NormalizationError, match=r"¿Quisiste decir AA"):
        normalize_airline("Amercan Airlines", AIRLINES)


def test_normalize_airline_alias_fuera_de_la_bd():
    # Si el dataset no tuviera WN, el alias SW tampoco debe valer.
    with pytest.raises(NormalizationError):
        normalize_airline("SW", AIRLINES - {"WN"})


# --------------------------------------------------------------------------- ciudad

@pytest.mark.parametrize("value, expected", [
    ("Dallas/Fort Worth, TX", "Dallas/Fort Worth, TX"),
    ("dallas/fort worth, tx", "Dallas/Fort Worth, TX"),
    ("Dallas / Fort Worth TX", "Dallas/Fort Worth, TX"),
    ("Dallas, TX", "Dallas, TX"),          # existe (Love Field): es válida
    ("DFW", "Dallas/Fort Worth, TX"), ("fll", "Fort Lauderdale, FL"),
    ("ORD", "Chicago, IL"), ("MDW", "Chicago, IL"), ("SJU", "San Juan, PR"),
    ("Fort Lauderdale", "Fort Lauderdale, FL"), ("Fort Worth", "Dallas/Fort Worth, TX"),
    ("Chicago", "Chicago, IL"), ("Nueva York", None),
])
def test_normalize_city(value, expected):
    if expected is None:
        with pytest.raises(NormalizationError):
            normalize_city(value, cities=CITIES, iata=IATA)
    else:
        assert normalize_city(value, cities=CITIES, iata=IATA) == expected


def test_normalize_city_ambigua_no_elige():
    with pytest.raises(NormalizationError) as exc:
        normalize_city("Dallas", cities=CITIES, iata=IATA)
    assert exc.value.suggestions == ["Dallas, TX", "Dallas/Fort Worth, TX"]

    with pytest.raises(NormalizationError) as exc:
        normalize_city("Columbus", cities=CITIES, iata=IATA)
    assert exc.value.suggestions == ["Columbus, GA", "Columbus, OH"]


def test_normalize_city_sugiere_parecidas():
    with pytest.raises(NormalizationError) as exc:
        normalize_city("Fort Lauderdal, FL", field="destination", cities=CITIES, iata=IATA)
    assert exc.value.field == "destination"
    assert "Fort Lauderdale, FL" in exc.value.suggestions


def test_normalize_city_iata_fuera_del_dataset():
    with pytest.raises(NormalizationError, match="BGR"):
        normalize_city("BGR", cities=CITIES, iata=IATA)


def test_normalize_city_sin_csv_iata():
    with pytest.raises(NormalizationError):
        normalize_city("DFW", cities=CITIES, iata={})


@pytest.mark.parametrize("value", ["", "   ", None, 12])
def test_normalize_city_vacia(value):
    with pytest.raises(NormalizationError):
        normalize_city(value, cities=CITIES, iata=IATA)


# --------------------------------------------------------------------------- mes

@pytest.mark.parametrize("value, expected", [
    (7, 7), ("07", 7), ("7", 7), (12.0, 12), ("julio", 7), ("Julio", 7), ("July", 7),
    ("jul", 7), ("ago", 8), ("Sept.", 9), ("diciembre", 12), ("febrero", 2),
])
def test_parse_month_ok(value, expected):
    assert parse_month(value) == expected


@pytest.mark.parametrize("value", [0, 13, -1, "0", "verano", None, True, 7.5])
def test_parse_month_rechaza(value):
    with pytest.raises(NormalizationError):
        parse_month(value)


# --------------------------------------------------------------------------- hora

@pytest.mark.parametrize("value, expected", [
    ("13:00", 1300), ("05:00", 500), ("5:00", 500), ("23:00", 2300), ("00:00", 0),
    ("13.30", 1330), ("13h", 1300), ("13 h", 1300), ("13h30", 1330),
    ("1300", 1300), ("0705", 705), ("830", 830),
    ("1:30 PM", 1330), ("11 PM", 2300), ("8:00 PM", 2000), ("2 PM", 1400),
    ("7 a.m.", 700), ("12 AM", 0), ("12 PM", 1200),
    ("6 de la tarde", 1800), ("7 de la mañana", 700), ("10 de la noche", 2200),
    ("a las 7", 700), ("las 20:00", 2000), ("mediodía", 1200),
    # Enteros: 0-23 = hora en punto (B10: 5 → 05:00, 23 → 23:00); el resto HHMM.
    (5, 500), (23, 2300), (0, 0), (1300, 1300), (130, 130), (2359, 2359),
])
def test_parse_time_ok(value, expected):
    assert parse_time(value) == expected


@pytest.mark.parametrize("value", [
    "25:00", "13:75", "13 PM", "0 AM", "por la tarde", "", 2400, 1375, -5, None, True,
])
def test_parse_time_rechaza(value):
    with pytest.raises(NormalizationError) as exc:
        parse_time(value)
    assert exc.value.field == "scheduled_dep"


def test_format_hhmm():
    assert format_hhmm(500) == "05:00"
    assert format_hhmm(1330) == "13:30"
    assert format_hhmm(0) == "00:00"


# --------------------------------------------------------------------------- inventos (P7)

@pytest.mark.parametrize("text, month, hour", [
    # Frases de los bloques parcial / vuelo_completo / redaccion de B10
    ("¿Suelen retrasarse los vuelos de American Airlines de Miami, FL a Jacksonville, FL?", False, False),
    ("¿Cómo va el vuelo de Pittsburgh, PA a Chicago, IL de las 20:00?", False, True),
    ("Vuelo de Southwest de Houston, TX a Panama City, FL en julio, ¿tendrá retraso?", True, False),
    ("Will the Frontier flight from Denver, CO to Fort Lauderdale, FL on March 14, 2023 "
     "departing at 11 PM be delayed?", True, True),
    ("vuelo WN HOU-DAL 12 ago 2023 salida 19:00, va con retraso?", True, True),
    ("retraso del delta columbus, oh a atlanta, ga el 9 de julio de 2023 a las 6 de la tarde", True, True),
    ("AA DFW → FLL, marzo 2023, 2 PM. ¿Se retrasará?", True, True),
    ("Vuelo UA Sacramento, CA → Denver, CO, 14/09/2023, salida 16h", True, True),
    ("¿Qué aerolíneas acumulan más retraso?", False, False),
])
def test_grounded_in_query(text, month, hour):
    assert grounded_in_query(text, "month") is month
    assert grounded_in_query(text, "scheduled_dep") is hour


def test_grounded_in_query_todo_el_dataset_b10():
    """Las menciones detectadas coinciden con los campos esperados en los 35 casos de vuelo."""
    import json
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "evals" / "dataset.jsonl"
    if not path.exists():
        pytest.skip("sin dataset de evaluación")
    for line in path.read_text(encoding="utf-8").splitlines():
        case = json.loads(line)
        if case["block"] not in ("vuelo_completo", "parcial", "redaccion"):
            continue
        fc = case["expected"].get("flight_context") or {}
        assert grounded_in_query(case["query"], "month") is ("month" in fc), case["id"]
        assert grounded_in_query(case["query"], "scheduled_dep") is ("scheduled_dep" in fc), case["id"]


# --------------------------------------------------------------------------- normalize_tool_args

@pytest.fixture
def _catalogs(monkeypatch):
    monkeypatch.setattr(normalization.catalog, "valid_airlines", lambda: frozenset(AIRLINES))
    monkeypatch.setattr(normalization.catalog, "valid_cities", lambda: tuple(CITIES))
    monkeypatch.setattr(normalization.catalog, "iata_to_city", lambda: IATA)


def test_normalize_tool_args_stats(_catalogs):
    args, notes = normalization.normalize_tool_args(
        "get_flight_historical_stats",
        {"airline": "SW", "origin": "DFW", "destination": "FLL", "month": "3", "scheduled_dep": 130},
        "Southwest DFW-FLL el 3 de marzo a las 01:30",
    )
    assert args == {"airline": "WN", "origin": "Dallas/Fort Worth, TX",
                    "destination": "Fort Lauderdale, FL", "month": 3, "scheduled_dep": "01:30"}
    assert any("'SW' → 'WN'" in n for n in notes)


def test_normalize_tool_args_descarta_lo_no_mencionado(_catalogs):
    args, notes = normalization.normalize_tool_args(
        "get_flight_historical_stats",
        {"airline": "AA", "origin": "Miami, FL", "destination": "Chicago, IL",
         "month": 1, "scheduled_dep": "08:30"},
        "¿Suelen retrasarse los AA de Miami a Chicago?",
    )
    assert "month" not in args and "scheduled_dep" not in args
    assert len(notes) == 2


def test_normalize_tool_args_sin_texto_no_contrasta(_catalogs):
    args, _ = normalization.normalize_tool_args(
        "get_flight_historical_stats",
        {"airline": "AA", "origin": "Miami, FL", "destination": "Chicago, IL",
         "month": 1, "scheduled_dep": "08:30"},
        "",
    )
    assert args["month"] == 1 and args["scheduled_dep"] == "08:30"


def test_normalize_tool_args_cascade(_catalogs):
    args, _ = normalization.normalize_tool_args(
        "get_cascade_risk_context",
        {"origin": "ORD", "month": "julio", "dep_hour": "13:00", "delay_minutes": "45"},
        "vuelo de Chicago en julio a las 13:00",
    )
    assert args == {"origin": "Chicago, IL", "month": 7, "dep_hour": 13, "delay_minutes": 45.0}

    with pytest.raises(NormalizationError):
        normalization.normalize_tool_args(
            "get_cascade_risk_context", {"origin": "ORD", "month": 7, "dep_hour": 30}, "")
    with pytest.raises(NormalizationError, match="month"):
        normalization.normalize_tool_args(
            "get_cascade_risk_context", {"origin": "ORD", "month": 7, "dep_hour": 9},
            "¿cascada desde Chicago?")


def test_normalize_tool_args_otras_tools_sin_cambios():
    assert normalization.normalize_tool_args("get_top_delay_airports", {"limit": 5}, "x") == ({"limit": 5}, [])


@pytest.mark.parametrize("text,months", [
    ("WN HOU-DAL 12 ago 2023 salida 19:00", {8}),
    ("el 1 de abril de 2023", {4}),
    ("April 3 2023, 8:00 PM", {4}),
    ("salida el 15 mar a las 10:00", {3}),
    ("This flight may be delayed", set()),   # «may» sin número no es mes
    ("vuelo del 14/03/2023", set()),          # fechas numéricas: no cuentan
    ("¿Qué tal la puntualidad de Delta en marzo?", {3}),
])
def test_months_named(text, months):
    # B11: meses que nombra la consulta, para validar el del clasificador.
    from sgida.tools.normalization import months_named
    assert months_named(text) == months


# --- Consultas encadenadas (B23) ---------------------------------------------

@pytest.mark.parametrize("query", [
    "¿Qué aerolíneas tienen más retraso y qué tal va la peor en diciembre?",
    "¿Cuál es el aeropuerto con más retrasos y a qué horas se retrasan más sus vuelos?",
    "¿Qué aerolínea tiene más retraso y cómo le va en la ruta de Chicago, IL a New York, NY?",
    "¿Qué aeropuerto tiene más retrasos? Dame el histórico de AA desde ese aeropuerto.",
])
def test_looks_chained(query):
    assert looks_chained(query)


@pytest.mark.parametrize("query", [
    "¿Qué aeropuertos tienen más retrasos?",
    "¿Cuál es la peor aerolínea?",
    "Dame un resumen de los aeropuertos y las franjas horarias más problemáticas.",
    "¿Es mejor volar por la mañana o por la tarde para evitar retrasos?",
])
def test_no_looks_chained(query):
    assert not looks_chained(query)


def test_dataset_encadenadas_y_generales():
    import json
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "evals" / "dataset.jsonl"
    for case in map(json.loads, path.read_text(encoding="utf-8").splitlines()):
        if case["block"] in ("encadenada", "general", "filtro"):
            assert looks_chained(case["query"]) == (case["block"] == "encadenada"), case["id"]
