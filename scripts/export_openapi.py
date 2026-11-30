"""
scripts/export_openapi.py
=========================
Vuelca el contrato OpenAPI de la API a `frontend/openapi.json` (evolutivo
B9-frontend-typescript).

De ese fichero, `npm run gen:api` genera los tipos TypeScript del frontend
(`frontend/src/api/schema.d.ts`). El test `tests/unit/test_openapi_contract.py`
falla si el fichero no coincide con la API actual: así, si cambias un
`response_model` y no lo regeneras, CI te avisa.

    uv run python scripts/export_openapi.py
    cd frontend && npm run gen:api
"""

from __future__ import annotations

import json
from pathlib import Path

from sgida.api.app import app

OUTPUT = Path(__file__).resolve().parents[1] / "frontend" / "openapi.json"


def main() -> None:
    # sort_keys: el fichero no cambia si solo cambia el orden de las claves.
    OUTPUT.write_text(
        json.dumps(app.openapi(), indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"OpenAPI escrito en {OUTPUT}")


if __name__ == "__main__":
    main()
