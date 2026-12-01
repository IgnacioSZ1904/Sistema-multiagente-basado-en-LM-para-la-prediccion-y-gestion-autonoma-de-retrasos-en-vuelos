"""Script del lookup IATA → ciudad (evolutivo B15-normalizar-entradas)."""

from __future__ import annotations

import csv
import importlib.util
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "build_airport_lookup.py"
_spec = importlib.util.spec_from_file_location("build_airport_lookup", _SCRIPT)
lookup = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lookup)

SAMPLE = (
    '﻿"Code","Description"\n'
    '"DFW","Dallas/Fort Worth, TX: Dallas/Fort Worth International"\n'
    '"DAL","Dallas, TX: Dallas Love Field"\n'
    '"ORD","Chicago, IL: Chicago O\'Hare International"\n'
    '"XYZ","Nowhere, ZZ: Nowhere Field"\n'
    '"01A","Afognak Lake, AK: Afognak Lake Airport"\n'
)


def test_parse_lookup_toma_la_ciudad_antes_de_los_dos_puntos():
    parsed = lookup.parse_lookup(SAMPLE.lstrip("﻿"))
    assert parsed["DFW"] == "Dallas/Fort Worth, TX"
    assert parsed["ORD"] == "Chicago, IL"


def test_filter_to_db_y_escritura(tmp_path):
    parsed = lookup.parse_lookup(SAMPLE.lstrip("﻿"))
    mapping = lookup.filter_to_db(parsed, {"Dallas/Fort Worth, TX", "Dallas, TX", "Chicago, IL"})
    assert set(mapping) == {"DFW", "DAL", "ORD"}

    out = tmp_path / "airports_iata.csv"
    lookup.write_csv(mapping, out)
    with out.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert rows[0] == {"iata": "DAL", "city": "Dallas, TX"}
    assert len(rows) == 3


def test_decode_lookup_acepta_utf8_y_windows_1252():
    assert lookup.decode_lookup("\ufeffCode".encode("utf-8")) == "Code"
    latin = '"SIG","San Juan, PR: Fernando Luis Rib\xe1s Dominicci"'.encode("cp1252")
    assert "Rib\xe1s" in lookup.decode_lookup(latin)
    assert lookup.decode_lookup(b"\xcd") == "\xcd"
