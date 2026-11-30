"""
Contrato entre backend y frontend (evolutivo B9-frontend-typescript).

`frontend/openapi.json` es la copia del OpenAPI de la que se generan los
tipos TypeScript. Si este test falla, la API ha cambiado: ejecuta

    uv run python scripts/export_openapi.py
    cd frontend && npm run gen:api

y commitea los dos ficheros regenerados.
"""

import json
from pathlib import Path

from sgida.api.app import app

FRONTEND_OPENAPI = Path(__file__).resolve().parents[2] / "frontend" / "openapi.json"


def test_frontend_openapi_matches_api():
    saved = json.loads(FRONTEND_OPENAPI.read_text(encoding="utf-8"))
    assert saved == app.openapi(), (
        "frontend/openapi.json está desactualizado: ejecuta "
        "`uv run python scripts/export_openapi.py` y `npm run gen:api`."
    )
