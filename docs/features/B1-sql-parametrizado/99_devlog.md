# Devlog: B1-sql-parametrizado

## 2026-11-28

- **Fases 1-3** aprobadas por Ignacio: P1-b (parametrizar todo), P2-a (`params` en los dos `_query()`), P3-a+b (tests con BD + test estático), P4 (tests en su PC, git lo gestiona él), P5-b (marcadores `$nombre`).
- **Evolutivos antiguos renombrados** `01-` a `07-` por orden cronológico; regla añadida a `CLAUDE.md`, rutas del README actualizadas.
- **T1.2 referencia (antes del cambio):** `test_analytical_tools.py` + `test_disruption_tools.py` → 38 passed, 1 failed (`TestGetDelayByHour::test_hours_are_in_valid_range`, `hour=24`). Fallo previo e independiente de B1.
- **T2.1-T2.2:** 8 consultas pasan a SQL fijo con `$nombre`; se quita la `f` de todas las cadenas SQL; filtro `exclude_airline` como condición fija; `hour` de `get_airport_ground_activity` rellenado en Python. Se respetan finales de línea CRLF.
- **T3.1-T3.2:** `tests/unit/test_sql_safety.py` con 11 tests (1 estático con `ast`, 5 de apóstrofo, 5 de inyección). El estático detecta las 8 consultas en el código antiguo y 0 en el nuevo.
- **T3.3 después del cambio:** 49 passed, 1 failed (el mismo `hour=24`). Suite completa: 237 passed, 1 failed (el mismo), 38 warnings (DeprecationWarning starlette/httpx, UserWarning sklearn "X does not have valid feature names"). DuckDB 1.4.0.

### Hallazgo fuera de alcance
El fallo `hour=24` lo causa `CAST(CRSDepTime / 100 AS INTEGER)`: en DuckDB `/` es división decimal y `CAST` **redondea**, así que 2359 → 23,59 → 24 y cualquier vuelo de HH:30 a HH:59 se asigna a la hora siguiente. `data/train_delay_model.py` ya lo documenta ("OJO 2") y usa `//`, pero las tools siguen con `CAST` en 5 consultas. Se propone como evolutivo aparte.
