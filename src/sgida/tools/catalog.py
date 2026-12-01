"""
src/sgida/tools/catalog.py
==========================
Catálogo de valores válidos para los argumentos de las tools de vuelo
(evolutivo B15-normalizar-entradas).

Fuentes:
  - Aerolíneas y ciudades válidas: la propia BD (tablas `agg_airline` y
    `agg_route`). Es la fuente de verdad: si la BD cambia, el catálogo
    cambia con ella y no hay listas a mano que se desactualicen.
  - Códigos IATA → ciudad: `src/sgida/data/airports_iata.csv`, generado
    por `scripts/build_airport_lookup.py` desde el lookup oficial de BTS
    (`L_AIRPORT`). El Parquet no trae códigos IATA, solo nombres de ciudad.
  - Nombres comerciales y alias de aerolíneas: diccionarios estáticos de
    este módulo (son pocos y no cambian).

Las lecturas de la BD y del CSV se cachean por ruta: se hacen una vez por
proceso (son tablas de una fila por grupo, unos milisegundos).
"""

from __future__ import annotations

import csv
import logging
from functools import lru_cache
from pathlib import Path

from sgida.config.db import query
from sgida.config.settings import Settings

logger = logging.getLogger(__name__)

IATA_CSV_PATH = Path(__file__).resolve().parent.parent / "data" / "airports_iata.csv"

# Nombre comercial de cada código (`Marketing_Airline_Network`). Se usa en
# los mensajes de error para que el LLM vea a qué corresponde cada código.
AIRLINE_DISPLAY_NAMES: dict[str, str] = {
    "AA": "American Airlines",
    "AS": "Alaska Airlines",
    "B6": "JetBlue",
    "DL": "Delta Air Lines",
    "F9": "Frontier Airlines",
    "G4": "Allegiant Air",
    "HA": "Hawaiian Airlines",
    "NK": "Spirit Airlines",
    "UA": "United Airlines",
    "VX": "Virgin America",
    "WN": "Southwest Airlines",
}

# Nombres (ya en minúsculas y sin tildes) que se aceptan como aerolínea.
AIRLINE_ALIASES: dict[str, str] = {
    "american": "AA", "american airlines": "AA",
    "alaska": "AS", "alaska airlines": "AS",
    "jetblue": "B6", "jet blue": "B6", "jetblue airways": "B6",
    "delta": "DL", "delta air lines": "DL", "delta airlines": "DL",
    "frontier": "F9", "frontier airlines": "F9",
    "allegiant": "G4", "allegiant air": "G4",
    "hawaiian": "HA", "hawaiian airlines": "HA",
    "spirit": "NK", "spirit airlines": "NK",
    "united": "UA", "united airlines": "UA",
    "virgin america": "VX",
    "southwest": "WN", "southwest airlines": "WN",
}

# Códigos erróneos que los LLM generan y que solo pueden significar una
# aerolínea del dataset (decisión P3B). No se incluyen `AM` (Aeroméxico)
# ni `JL` (Japan Airlines): son aerolíneas reales y mapearlas convertiría
# un error en un dato falso.
AIRLINE_WRONG_CODES: dict[str, str] = {
    "SW": "WN",  # Southwest
    "JB": "B6",  # JetBlue
    "FR": "F9",  # Frontier (FR es Ryanair, que no opera en EE. UU.)
}


@lru_cache(maxsize=4)
def _valid_airlines(db_path: str) -> frozenset[str]:
    return frozenset(r["airline"] for r in query("SELECT airline FROM agg_airline"))


@lru_cache(maxsize=4)
def _valid_cities(db_path: str) -> tuple[str, ...]:
    rows = query(
        "SELECT origin AS city FROM agg_route UNION SELECT destination FROM agg_route"
    )
    return tuple(sorted(r["city"] for r in rows if r["city"]))


@lru_cache(maxsize=4)
def _iata_to_city(csv_path: str) -> dict[str, str]:
    path = Path(csv_path)
    if not path.exists():
        logger.warning(
            "No existe %s: los códigos IATA no se traducirán. "
            "Genéralo con scripts/build_airport_lookup.py.", path,
        )
        return {}
    with path.open(encoding="utf-8", newline="") as fh:
        return {row["iata"].upper(): row["city"] for row in csv.DictReader(fh)}


def valid_airlines() -> frozenset[str]:
    """Códigos de aerolínea presentes en la BD."""
    return _valid_airlines(str(Settings.DB_PATH))


def valid_cities() -> tuple[str, ...]:
    """Ciudades (origen o destino) presentes en la BD, en formato «Ciudad, ST»."""
    return _valid_cities(str(Settings.DB_PATH))


def iata_to_city() -> dict[str, str]:
    """Código IATA → ciudad en el formato de la BD."""
    return _iata_to_city(str(IATA_CSV_PATH))


def clear_cache() -> None:
    """Vacía las cachés (tests o cambio de BD en caliente)."""
    _valid_airlines.cache_clear()
    _valid_cities.cache_clear()
    _iata_to_city.cache_clear()
