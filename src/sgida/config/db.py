"""
src/sgida/config/db.py
======================
Único punto de acceso de lectura a la base de datos analítica
(evolutivo B4-datos-vista-agregados).

- Una conexión DuckDB de solo lectura por proceso y por ruta
  (`get_connection`). Abrirla cuesta: se hace una vez y se reutiliza.
- Un cursor nuevo por consulta (`query`). FastAPI ejecuta los
  endpoints síncronos en un pool de hilos y una conexión DuckDB no debe
  usarse a la vez desde dos hilos; cada cursor sí es independiente.
- Los valores se pasan siempre en `params` con marcadores `$nombre`,
  nunca interpolados en el SQL (evolutivo B1-sql-parametrizado).
- La primera vez que se usa una base de datos se comprueba que se
  construyó con el mismo umbral de retraso que `Settings`: los
  agregados lo llevan "horneado" (ver `src/sgida/pipeline/ingestion.py`).
"""

from __future__ import annotations

import logging
import threading
from typing import Optional

import duckdb

from sgida.config.settings import Settings

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_connections: dict[str, duckdb.DuckDBPyConnection] = {}


def get_connection(path: Optional[str] = None) -> duckdb.DuckDBPyConnection:
    """
    Devuelve la conexión compartida de solo lectura para `path`
    (por defecto `Settings.DB_PATH`). Se cachea por ruta para que, si
    la ruta cambia (los tests la redirigen a una BD temporal), no se
    siga usando la base de datos anterior.
    """
    path = path or Settings.DB_PATH
    with _lock:
        con = _connections.get(path)
        if con is None:
            con = duckdb.connect(path, read_only=True)
            _connections[path] = con
            _check_schema(con, path)
        return con


def close_all() -> None:
    """Cierra todas las conexiones abiertas (tests y reconstrucción de la BD)."""
    with _lock:
        for con in _connections.values():
            con.close()
        _connections.clear()


def query(sql: str, params: Optional[dict] = None) -> list[dict]:
    """Ejecuta `sql` con `params` en un cursor propio y devuelve una lista de dicts."""
    cur = get_connection().cursor()
    try:
        rel = cur.execute(sql, params or {})
        # description es None en sentencias que no devuelven columnas
        if not rel.description:
            return []
        cols = [d[0] for d in rel.description]
        return [dict(zip(cols, row)) for row in rel.fetchall()]
    finally:
        cur.close()


def _check_schema(con: duckdb.DuckDBPyConnection, path: str) -> None:
    """Avisa si la BD es de antes de B4 o se construyó con otro umbral."""
    try:
        row = con.execute(
            "SELECT value FROM schema_meta WHERE key = 'delay_threshold_minutes'"
        ).fetchone()
    except duckdb.CatalogException:
        logger.warning(
            "La base de datos %s no tiene 'schema_meta' (esquema anterior a B4). "
            "Reconstrúyela con: sgida-ingest", path,
        )
        return
    tables = {r[0] for r in con.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
    ).fetchall()}
    if "agg_cube" not in tables:
        logger.warning(
            "La base de datos %s no tiene 'agg_cube' (esquema anterior a B23): "
            "las tools exploratorias fallarán. Reconstrúyela con: sgida-ingest", path,
        )
    built_with = int(row[0]) if row else None
    if built_with != Settings.DELAY_THRESHOLD_MINUTES:
        logger.warning(
            "Los agregados de %s se construyeron con un umbral de %s min, pero "
            "DELAY_THRESHOLD_MINUTES=%s. Los porcentajes de retraso no coincidirán "
            "hasta reconstruir la BD con: sgida-ingest",
            path, built_with, Settings.DELAY_THRESHOLD_MINUTES,
        )
