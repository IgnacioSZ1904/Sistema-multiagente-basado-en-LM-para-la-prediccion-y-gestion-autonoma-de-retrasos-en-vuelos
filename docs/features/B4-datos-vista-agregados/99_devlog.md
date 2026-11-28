# Devlog: B4-datos-vista-agregados

## 2026-11-28 — T1.1 y T1.2: medición inicial

Script `scripts/benchmark_tools.py`: 13 casos, un calentamiento y mediana de 5 ejecuciones, contra la BD real (`data/analytical_db.duckdb`, tabla `flights` con 30,1 M filas).

| Tool | Antes (mediana) |
|---|---|
| `get_top_delay_airports` | 139 ms |
| `get_top_delay_airlines` | 147 ms |
| `get_top_delay_routes` | 295 ms |
| `get_delay_by_month` | 72 ms |
| `get_delay_by_hour` | 171 ms |
| `get_delay_causes_breakdown` | 140 ms |
| `get_flight_historical_stats` | 33 ms |
| `get_cascade_risk_context` | 36 ms |
| `find_alternative_flights` | 131 ms |
| `estimate_affected_passengers` | 27 ms |
| `get_airport_ground_activity` | 116 ms |
| `_lookup_route_distance` | 81 ms |
| `routes_service._load_routes` | 258 ms |
| **Total** | **1.647 ms** |

Disco: `analytical_db.duckdb` 2.203.594.752 bytes; `Flight_Delay.parquet` 772.201.698 bytes.

Referencias: nada en el código usa `backend/data`; `Flight_Delay.parquet` solo lo leen `data/data_ingestion.py` y `scripts/make_test_db.py` (desde `data/`). La copia de `backend/data` se puede borrar sin riesgo.

**Observación:** DuckDB ya es rápido sobre la tabla (todo por debajo de 300 ms; los 480 ms de `_lookup_route_distance` medidos en 06 incluían abrir la conexión en frío). Frente a los 250-315 s del LLM en CPU, la ganancia en latencia será pequeña en términos absolutos; el beneficio principal de B4 es el disco (~2 GB) y unificar el acceso a datos. Riesgo a vigilar: que las consultas filtradas empeoren al leer de la vista sobre Parquet.

## 2026-11-28 — T2 y T3: implementación, tests y medición de después

- `config/db.py`: conexión de solo lectura por ruta (diccionario + `threading.Lock` en lugar del `lru_cache` del plan, para poder cerrarlas con `close_all()`; en Windows no se puede borrar un fichero abierto), cursor por consulta y aviso si `schema_meta` no coincide con el umbral o no existe.
- `build_schema()` en `data/data_ingestion.py`: vista `flights` + `agg_airport`, `agg_airline`, `agg_route`, `agg_month`, `agg_hour`, `agg_causes` + `schema_meta`.
- Tools generales sobre `agg_*`; disrupción, `_lookup_route_distance` y `routes_service` sobre `config.db.query`.
- `test_routes_service.py`: la fixture crea `agg_route` y cierra la conexión antes de borrar el fichero.
- `test_schema_equivalence.py` (16 tests). Comprobado que falla si se altera un agregado (`>` → `>=`).
- Comparación de las salidas de las 13 llamadas + variantes (25) sobre la muestra, antes y después: valores idénticos. Solo cambia el orden de empates (ya era aleatorio antes: el `ORDER BY` no tiene desempate).
- Suite: 261 passed (245 + 16); `ruff check .` limpio.

Reconstrucción: `analytical_db.duckdb` pasa de 2.203.594.752 a 2.109.440 bytes (2,1 MB). 30.132.672 filas en la vista.

| Tool | Antes | Después |
|---|---|---|
| `get_top_delay_airports` | 139 ms | 2 ms |
| `get_top_delay_airlines` | 147 ms | 2 ms |
| `get_top_delay_routes` | 295 ms | 2 ms |
| `get_delay_by_month` | 72 ms | 1 ms |
| `get_delay_by_hour` | 171 ms | 1 ms |
| `get_delay_causes_breakdown` | 140 ms | 2 ms |
| `get_flight_historical_stats` | 33 ms | 757 ms |
| `get_cascade_risk_context` | 36 ms | 368 ms |
| `find_alternative_flights` | 131 ms | 499 ms |
| `estimate_affected_passengers` | 27 ms | 152 ms |
| `get_airport_ground_activity` | 116 ms | 320 ms |
| `_lookup_route_distance` | 81 ms | 1 ms |
| `routes_service._load_routes` | 258 ms | 9 ms |
| **Total** | **1.647 ms** | **2.116 ms** |

**Se cumple el riesgo previsto:** las consultas filtradas empeoran entre 3 y 23 veces al leer del Parquet. Causa probable: el Parquet está ordenado por fecha, así que cada bloque (row group) contiene todas las ciudades y DuckDB no puede saltarse ninguno con sus estadísticas min/max; tiene que leer los 772 MB. Decisión de Ignacio: opción A, reordenar el Parquet.

## 2026-11-28 — Opción A: Parquet ordenado

`scripts/sort_parquet.py`: reescribe el Parquet con `ORDER BY OriginCityName, Month, DestCityName` (zstd, límite de 4 GB de memoria, disco temporal), comprueba filas, nº de orígenes y sumas de retrasos y distancia, y solo entonces sustituye el original. En tu PC: 68 s, 30.132.672 filas iguales, 772 MB → 638 MB (ordenado comprime mejor). No hace falta reconstruir la BD: la vista apunta a la misma ruta.

| Tool | Antes de B4 | Vista | Vista + Parquet ordenado |
|---|---|---|---|
| `get_top_delay_airports` | 139 ms | 2 ms | 2 ms |
| `get_top_delay_airlines` | 147 ms | 2 ms | 2 ms |
| `get_top_delay_routes` | 295 ms | 2 ms | 2 ms |
| `get_delay_by_month` | 72 ms | 1 ms | 1 ms |
| `get_delay_by_hour` | 171 ms | 1 ms | 1 ms |
| `get_delay_causes_breakdown` | 140 ms | 2 ms | 3 ms |
| `get_flight_historical_stats` | 33 ms | 757 ms | 33 ms |
| `get_cascade_risk_context` | 36 ms | 368 ms | 30 ms |
| `find_alternative_flights` | 131 ms | 499 ms | 37 ms |
| `estimate_affected_passengers` | 27 ms | 152 ms | 27 ms |
| `get_airport_ground_activity` | 116 ms | 320 ms | 32 ms |
| `_lookup_route_distance` | 81 ms | 1 ms | 0 ms |
| `routes_service._load_routes` | 258 ms | 9 ms | 9 ms |
| **Total** | **1.647 ms** | **2.116 ms** | **179 ms** |

Resultado: 9,2 veces más rápido en total, ninguna tool más lenta que antes, y en disco 2,2 GB + 772 MB → 2,1 MB + 638 MB (sin contar la copia de `backend/data`, otros 772 MB, que se borra en T4.1). Tests en tu PC: 261 passed.

README: añadido `sort_parquet.py` al paso de instalación y explicado el esquema.

Notas:
- Si se regenera la muestra con `scripts/make_test_db.py` sobre el Parquet ordenado, el muestreo aleatorio (`REPEATABLE(42)`) puede elegir otras filas, porque depende del orden. No hace falta regenerarla.
- La API mantiene abierta la conexión: para reconstruir la BD hay que pararla antes (en Windows no se puede borrar un fichero abierto).
- Fuera de alcance: los `ORDER BY` de las tools no tienen desempate, así que los empates pueden salir en distinto orden entre ejecuciones (ya pasaba antes de B4).
