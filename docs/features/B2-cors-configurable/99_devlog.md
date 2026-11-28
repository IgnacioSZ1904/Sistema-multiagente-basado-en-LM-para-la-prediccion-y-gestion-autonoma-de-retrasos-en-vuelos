# Devlog: B2-cors-configurable

## 2026-11-28
- Fases 1-3 aprobadas: P1-a (CSV), P2-a (sin credenciales), P3-a (GET/POST + Content-Type), P4 (`test_cors.py` nuevo).
- T1.1-T1.3: `_parse_csv` y `Settings.CORS_ORIGINS` (por defecto `http://localhost:5173,http://127.0.0.1:5173`); `app.py` con CORS de mínimo privilegio; `.env.example` documentado.
- T2.1-T2.2: `tests/unit/test_cors.py` (7 tests) + `tests/integration/test_api_routes.py` (7) → 14 passed en 0,73 s. Un warning de librería (Starlette TestClient + httpx deprecado), ajeno al cambio.
- Pendiente: validación manual de Ignacio desde el frontend.
