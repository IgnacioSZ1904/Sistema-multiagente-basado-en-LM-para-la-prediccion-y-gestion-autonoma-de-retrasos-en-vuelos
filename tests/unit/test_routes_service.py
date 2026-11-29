"""
tests/unit/test_routes_service.py
=================================
Tests de src/sgida/api/services/routes_service.py contra un fichero DuckDB
temporal y pequeño (no el dataset real de 30M filas), para poder verificar
de forma determinista deduplicación, orden alfabético y cacheo en memoria.

Desde B4-datos-vista-agregados el servicio lee `agg_route` (una fila por
ruta, construida con un GROUP BY), así que la fixture crea esa tabla.
"""

from __future__ import annotations

import duckdb
import pytest

from sgida.api.services import routes_service
from sgida.config import db
from sgida.config.settings import Settings


@pytest.fixture
def small_flights_db(tmp_path, monkeypatch):
    db_path = tmp_path / "test_flights.duckdb"
    con = duckdb.connect(str(db_path))
    con.execute("CREATE TABLE flights (OriginCityName VARCHAR, DestCityName VARCHAR)")
    con.executemany(
        "INSERT INTO flights VALUES (?, ?)",
        [
            ("Chicago, IL", "Denver, CO"),
            ("Chicago, IL", "Atlanta, GA"),
            ("Chicago, IL", "Atlanta, GA"),  # duplicado, debe deduplicarse
            ("Atlanta, GA", "Chicago, IL"),
            ("Denver, CO", None),  # destino nulo: la fila se descarta
        ],
    )
    # Mismo agrupado que agg_route en src/sgida/pipeline/ingestion.py::build_schema
    con.execute(
        "CREATE TABLE agg_route AS "
        "SELECT OriginCityName AS origin, DestCityName AS destination "
        "FROM flights GROUP BY OriginCityName, DestCityName"
    )
    con.close()

    monkeypatch.setattr(Settings, "DB_PATH", str(db_path))
    routes_service._cache = None
    yield db_path
    routes_service._cache = None
    db.close_all()


class TestGetRoutes:
    def test_origins_are_deduplicated_and_sorted(self, small_flights_db):
        data = routes_service.get_routes()
        assert data["origins"] == ["Atlanta, GA", "Chicago, IL"]

    def test_destinations_per_origin_are_deduplicated_and_sorted(self, small_flights_db):
        data = routes_service.get_routes()
        assert data["routes"]["Chicago, IL"] == ["Atlanta, GA", "Denver, CO"]
        assert data["routes"]["Atlanta, GA"] == ["Chicago, IL"]

    def test_origin_with_only_null_destination_is_excluded(self, small_flights_db):
        data = routes_service.get_routes()
        assert "Denver, CO" not in data["origins"]
        assert "Denver, CO" not in data["routes"]

    def test_result_is_cached_after_first_call(self, small_flights_db):
        first = routes_service.get_routes()

        # Cierra la conexión compartida y elimina el fichero para forzar un
        # fallo si se reconsultara la BD (Windows no deja borrar un fichero
        # abierto).
        db.close_all()
        small_flights_db.unlink()

        second = routes_service.get_routes()
        assert second == first
