# Devlog: B15-normalizar-entradas

## 01-12-2026 · T1–T2 (catálogo y normalizadores, en la nube)

### Cambios
- **`src/sgida/tools/catalog.py`** (nuevo): de dónde salen los valores válidos.
  - Aerolíneas (`agg_airline`) y ciudades (origen y destino de `agg_route`): se leen de la BD con una caché por ruta de BD.
  - `AIRLINE_ALIASES`: nombres comerciales ES/EN → código.
  - `AIRLINE_WRONG_CODES`: `SW`→WN, `JB`→B6, `FR`→F9 (P3B). `AM` y `JL` se excluyen a propósito.
  - `iata_to_city()`: lee `src/sgida/data/airports_iata.csv`. Si el CSV no existe, devuelve `{}` y avisa en el log, así que un código IATA da un error con sugerencias pero nada se rompe.
- **`src/sgida/tools/normalization.py`** (nuevo): funciones puras con catálogos inyectables.
  - `normalize_airline`: código, nombre o alias inequívoco. Lo demás da error con la lista de códigos y un «¿quisiste decir…?».
  - `normalize_city`: busca primero exacta (sin tildes, mayúsculas ni comas), luego IATA y luego el nombre sin estado (también cada parte de «Dallas/Fort Worth»). Si es ambigua, da error con las opciones (`Dallas`, `Columbus`).
  - `parse_month`: 1-12, «07», nombres ES/EN y abreviaturas. Rechaza `0` (el invento de gpt-oss-20b).
  - `parse_time` → HHMM. Acepta «13:00», «13h30», «1300», «1:30 PM», «11 PM», «6 de la tarde», «a las 7» y «mediodía». Los enteros de 0 a 23 se leen como hora en punto (`5`→05:00, `23`→23:00) y los demás como HHMM.
  - `NormalizationError(field, value, reason, suggestions)`: su mensaje es lo que verá el LLM (T5).
- **Tests:** `tests/unit/test_normalization.py` (todos los casos reales de B10 más casos límite) y `tests/unit/test_catalog.py` (contra la BD de prueba).

### Decisiones durante la ejecución
- **`Dallas, TX` es una ciudad válida** (Love Field). El error de qwen (DFW → «Dallas, TX») no se puede detectar con normalización: es un valor válido pero equivocado, como «Delta → AA». Queda en el análisis como no corregible.
- **Errores de formato que sí se pueden recuperar** (`5`→05:00, `23`→23:00): se aceptan los enteros de 0 a 23 como hora. `130` (por 13:00) y `180` (por 18:00) no se pueden recuperar con enteros. Se ataca con la firma `"HH:MM"` (T4) y no con heurísticas.
- **Las erratas en nombres de aerolínea no se corrigen en silencio** («Amercan Airlines»): dan error con la sugerencia y el LLM decide.

### Verificación (nube)
- pytest: 497 passed y 1 fallo ajeno: `test_openapi_contract` necesita `frontend/`, que no copié al entorno. En tu PC pasa.
- ruff: OK.
