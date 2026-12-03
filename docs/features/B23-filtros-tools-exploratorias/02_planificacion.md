# Planificación: B23-filtros-tools-exploratorias

Decisiones de Ignacio (03-12): **1A + hora** (filtro de hora de salida programada), **2B** (tabla agregada fina), **3A** (normalización de B15), **4A con mínimo de 10 vuelos**, **5A** (los resultados dicen qué filtros llevan y no se pisan), **6A** (aceptar más tokens), **7A** (tests + dataset; eval en la tanda final).

## D1. Tabla `agg_cube` (2B)

Una sola tabla nueva en `pipeline/ingestion.py::AGGREGATES`, agrupada por **aerolínea, origen, destino, mes y hora** (hora = `CRSDepTime // 100`; NULL si la hora no es válida):

| Columna | Cálculo |
|---|---|
| `n_flights` | `COUNT(*)` |
| `dep_delay_sum`, `n_dep`, `n_dep_delayed` | suma, conteo y retrasados (> umbral) de `DepDelayMinutes` |
| `arr_delay_sum`, `n_arr`, `n_arr_delayed` | lo mismo con `ArrDelayMinutes` |
| `carrier`, `weather`, `nas`, `security`, `late_aircraft` | sumas de minutos por causa |

- Las `agg_*` actuales **se quedan**: las usan `catalog.py` (valores válidos) y `routes_service` (explorador de rutas del frontend).
- `_check_schema` (en `config/db.py`) avisa si la BD no tiene `agg_cube`: «Reconstrúyela con: sgida-ingest».
- Tamaño estimado: 1-2 M de filas. Se mide al regenerar la BD en tu PC.

## D2. Tools con filtros (1A + hora)

Las 6 tools pasan a leer `agg_cube` con un `WHERE` opcional, siempre con parámetros (regla de B1, sin f-strings con valores del LLM). Un helper común construye el `WHERE`.

| Tool | Filtros opcionales |
|---|---|
| `get_top_delay_airports` | `airline`, `month`, `hour` |
| `get_top_delay_airlines` | `origin`, `month`, `hour` |
| `get_top_delay_routes` | `airline`, `origin`, `month`, `hour` |
| `get_delay_by_month` | `airline`, `origin`, `hour` |
| `get_delay_by_hour` | `airline`, `origin`, `month` |
| `get_delay_causes_breakdown` | `airline`, `origin`, `month`, `hour` |

- Sin filtros, cada tool devuelve **lo mismo que hoy**. Un test lo comprueba comparando con las `agg_*` en la BD de prueba.
- La salida sigue siendo una lista de filas. Los filtros se añaden en el ensamblado (D5), así no cambian los tipos del estado.

## D3. Normalización (3A)

`normalize_tool_args` cubre también las exploratorias:
- `airline` → `normalize_airline`;
- `origin` → `normalize_city` (acepta IATA);
- `month` → `parse_month`;
- `hour` → `parse_time`, quedándose con la hora (acepta `14`, `"14:00"`, `"2 PM"`).

Si un valor no existe, el LLM recibe el error con sugerencias, como en B15.

Diferencia con la tool de vuelo: aquí **no** se exige que el valor aparezca en la consulta (`grounded_in_query`). En una encadenada el valor viene del resultado anterior (B6, el peor aeropuerto…), no del texto del usuario.

## D4. Mínimo de vuelos (4A, 10)

- Cada grupo necesita al menos 10 vuelos (`HAVING`). El top de rutas sin filtros mantiene su mínimo actual de 100.
- Si con los filtros no queda ningún grupo, la tool devuelve `{"error": "Sin datos suficientes (mín. 10 vuelos) con esos filtros"}`.

## D5. Resultados con filtros (5A)

En `_assemble_analytics_result`:
- Una llamada **sin filtros** va a su campo de siempre (`top_delay_airlines`, `delay_by_month`…).
- Una llamada **con filtros** va a un campo nuevo, `filtered_results`, que es una lista de `{"tool", "filters", "result"}`. Así comunicación sabe que esos datos son, por ejemplo, «solo B6», y dos llamadas a la misma tool no se pisan.
- Nuevo campo `filtered_results` en `AnalyticsResult` (`state.py`). Comunicación lo recibe compactado, como el resto.

## D6. Esquemas y prompt (6A)

- Docstrings de una línea, con los filtros como argumentos opcionales.
- Una línea en el prompt del analítico: las exploratorias admiten filtros opcionales y sirven para la segunda parte de una consulta encadenada.
- Se suben los topes de `test_prompt_sizes.py` con el tamaño medido (+10 %).

## D7. Pruebas (7A)

- Tests unitarios con DuckDB en memoria: `agg_cube`, cada filtro, la equivalencia sin filtros, el mínimo de vuelos, el error sin datos y la normalización de los filtros.
- Tests del ensamblado: con y sin filtros, y llamadas repetidas.
- Dataset: 3 consultas nuevas (2 encadenadas y 1 general con filtro). Se miden en la tanda final.
- Tú: regenerar la BD (`sgida-ingest`), ejecutar pytest y la prueba manual con las dos consultas de hoy.

## Fuera de alcance

- Filtros por destino o año (P1C).
- Sustituir las `agg_*` por `agg_cube` (P2C).
