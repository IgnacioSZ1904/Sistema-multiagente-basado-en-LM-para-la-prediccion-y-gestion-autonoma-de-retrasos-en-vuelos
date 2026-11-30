# Frontend de SGIDA

React 18 + TypeScript (`strict`) + Vite 8. Requiere **Node 22.12 o superior**.

## Desarrollo

```bash
npm install
npm run dev
```

La aplicación espera el backend en `http://127.0.0.1:8000/api`. Para usar otra dirección, copia `.env.example` a `.env` y cambia `VITE_API_BASE_URL`.

## Comandos

| Comando | Qué hace |
|---|---|
| `npm run dev` | Servidor de desarrollo con recarga en caliente |
| `npm run build` | Comprueba tipos (`tsc -b`) y genera `dist/` |
| `npm run lint` | ESLint (TypeScript + reglas de hooks de React) |
| `npm run typecheck` | Solo la comprobación de tipos |
| `npm test` | Tests con Vitest + Testing Library |
| `npm run gen:api` | Regenera `src/api/schema.d.ts` desde `openapi.json` |

## Tipos de la API

Los tipos de las respuestas del backend se **generan**; no se escriben a mano.

1. `uv run python scripts/export_openapi.py` (desde la raíz) vuelca el OpenAPI de FastAPI en `frontend/openapi.json`.
2. `npm run gen:api` genera `src/api/schema.d.ts` con `openapi-typescript`.
3. `src/api/client.ts` usa esos tipos en cada llamada.

Si cambias un `response_model` del backend y olvidas regenerar, falla el test `tests/unit/test_openapi_contract.py`. Los eventos del streaming (SSE) no aparecen en OpenAPI y están tipados a mano en `src/lib/sse.ts`.
