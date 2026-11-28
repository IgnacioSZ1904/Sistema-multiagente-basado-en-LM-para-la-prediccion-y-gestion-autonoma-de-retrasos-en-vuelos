# Tareas pendientes: B4-datos-vista-agregados

> Estado: 🟡 En curso
> Última actualización: 2026-11-28

## Bloque 1 — Medición inicial
- [x] T1.1 — `scripts/benchmark_tools.py`
- [x] T1.2 — Ejecutar el benchmark sobre la BD actual y anotarlo en `99_devlog.md`

## Bloque 2 — Implementación
- [x] T2.1 — `config/db.py` (conexión por ruta, cursor por consulta, comprobación de umbral)
- [x] T2.2 — `data/data_ingestion.py`: `build_schema()` con vista y agregados
- [x] T2.3 — `tools/analytical_tools.py`: tools generales sobre `agg_*` y `config.db.query`
- [x] T2.4 — `tools/disruption_tools.py`, `agents/analytical_agent.py` y `routes_service.py` sobre `config.db.query`
- [x] T2.5 — `tests/conftest.py` usa `build_schema()`

## Bloque 3 — Pruebas y migración
- [x] T3.1 — `tests/unit/test_schema_equivalence.py` y tests de `config/db.py`
- [x] T3.2 — `ruff check .` y suite completa en verde
- [x] T3.3 — Reconstruir la BD real, benchmark otra vez y tabla antes/después en el devlog

## Bloque 3b — Opción A (decidida tras el benchmark)
- [x] T3.4 — `scripts/sort_parquet.py`, ejecutarlo y volver a medir
- [x] T3.5 — README: paso de instalación

## Bloque 4 — Cierre
- [ ] T4.1 — (Ignacio) Borrar `backend\data\Flight_Delay.parquet` y `__pycache__` de `backend\`; consulta de prueba en el chat
- [x] T4.2 — `99_devlog.md` y comandos git
