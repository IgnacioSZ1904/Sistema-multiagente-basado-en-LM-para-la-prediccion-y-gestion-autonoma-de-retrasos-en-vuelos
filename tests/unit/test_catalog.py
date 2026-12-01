"""
tests/unit/test_catalog.py
==========================
Catálogo de valores válidos leído de la BD de prueba (evolutivo
B15-normalizar-entradas).
"""

from __future__ import annotations

import pytest

from sgida.tools import catalog


@pytest.fixture(autouse=True)
def _clear_catalog_cache():
    catalog.clear_cache()
    yield
    catalog.clear_cache()


@pytest.mark.requires_db
def test_valid_airlines_lee_la_bd():
    airlines = catalog.valid_airlines()
    assert {"AA", "WN", "B6", "F9"} <= airlines
    assert all(len(a) == 2 for a in airlines)


@pytest.mark.requires_db
def test_valid_cities_lee_la_bd_en_formato_ciudad_estado():
    cities = catalog.valid_cities()
    assert "Dallas/Fort Worth, TX" in cities
    assert "Dallas, TX" in cities
    assert all(", " in c for c in cities)


def test_alias_apuntan_a_codigos_conocidos():
    known = set(catalog.AIRLINE_DISPLAY_NAMES)
    assert set(catalog.AIRLINE_ALIASES.values()) <= known
    assert set(catalog.AIRLINE_WRONG_CODES.values()) <= known
    # AM (Aeroméxico) y JL (Japan Airlines) son reales: no se mapean (P3B).
    assert "AM" not in catalog.AIRLINE_WRONG_CODES
    assert "JL" not in catalog.AIRLINE_WRONG_CODES


def test_iata_csv(tmp_path, monkeypatch):
    csv_path = tmp_path / "airports_iata.csv"
    csv_path.write_text("iata,city\nDFW,\"Dallas/Fort Worth, TX\"\nfll,\"Fort Lauderdale, FL\"\n",
                        encoding="utf-8")
    monkeypatch.setattr(catalog, "IATA_CSV_PATH", csv_path)
    assert catalog.iata_to_city() == {
        "DFW": "Dallas/Fort Worth, TX", "FLL": "Fort Lauderdale, FL",
    }


def test_iata_csv_ausente_devuelve_vacio(tmp_path, monkeypatch):
    monkeypatch.setattr(catalog, "IATA_CSV_PATH", tmp_path / "no_existe.csv")
    assert catalog.iata_to_city() == {}
