"""
src/sgida/api/services/routes_service.py
========================================
Catálogo de rutas (aeropuertos de origen y destinos alcanzables desde cada
uno) presente en `flights`, para poblar el explorador de rutas del
frontend (evolutivo explorador-rutas-aeropuertos).

No es una tool del agente: es un dato de referencia estático para la UI,
igual que history_service.py alimenta el panel de estado. Los datos no
cambian entre ingestas (ver src/sgida/pipeline/ingestion.py), así que el resultado
se cachea en memoria de proceso tras el primer cálculo.

Lee la tabla precalculada `agg_route` (una fila por ruta) en lugar de
hacer un DISTINCT sobre `flights` (evolutivo B4-datos-vista-agregados).
"""

from __future__ import annotations

from sgida.config import db

_cache: dict[str, object] | None = None


def get_routes() -> dict[str, object]:
    """Devuelve {"origins": [...], "routes": {origen: [destinos]}}, cacheado."""
    global _cache
    if _cache is None:
        _cache = _load_routes()
    return _cache


def _load_routes() -> dict[str, object]:
    rows = db.query(
        """
        SELECT origin, destination
        FROM agg_route
        WHERE origin IS NOT NULL AND destination IS NOT NULL
        """
    )

    routes: dict[str, set[str]] = {}
    for row in rows:
        routes.setdefault(row["origin"], set()).add(row["destination"])

    sorted_routes = {origin: sorted(destinations) for origin, destinations in routes.items()}
    origins = sorted(sorted_routes.keys())

    return {"origins": origins, "routes": sorted_routes}
