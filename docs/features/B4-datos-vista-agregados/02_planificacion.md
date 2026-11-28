# Planificación: B4-datos-vista-agregados

## 1. Enfoque técnico
La `.duckdb` deja de copiar el dataset: `flights` pasa a ser una **vista** sobre el Parquet, y se añaden **tablas agregadas** para las consultas generales. Todo el acceso pasa por `config/db.py` (una conexión por proceso, un cursor por consulta). El esquema lo crea una única función, `build_schema()`, que usan la ingesta y los tests. Se mide cada tool antes y después.

## 2. Decisiones de diseño
| Decisión | Alternativas consideradas | Justificación |
|---|---|---|
| `flights` como vista sobre Parquet (P1-b) | Tabla completa / tabla + agregados | Elimina 2,2 GB duplicados |
| Agregados solo para consultas generales (P2-a) | + perfil de vuelo | Las consultas concretas ya filtran bien |
| `config/db.py` único (P3-a) | Un `_query` por fichero | Un sitio para conexión, parámetros y errores |
| `build_schema()` compartida (P4-a) | SQL duplicado | Tests y producción con el mismo esquema |
| Benchmark antes/después (P5-a) | Sin medir | Prueba objetiva de la mejora |
| **Agregados guardan sumas y conteos, no medias** | Guardar la media ya calculada | `AVG = SUM / COUNT` reproduce exactamente el valor original y permite combinar filas si hiciera falta |
| **El umbral de retraso (15 min) se aplica al construir los agregados** y se guarda en una tabla `schema_meta` | Calcularlo en cada consulta | Es lo que hace rápidos los porcentajes. Si cambias `DELAY_THRESHOLD_MINUTES`, `config/db.py` detecta la diferencia y avisa de que hay que reconstruir |
| **Conexión cacheada por ruta** (`get_connection(path)`) | Una única conexión global | Los tests cambian `Settings.DB_PATH` al arrancar; con una caché por ruta no se queda abierta la BD equivocada |
| **Ruta absoluta del Parquet en la vista** | Ruta relativa | DuckDB resuelve rutas relativas según el directorio desde el que se ejecuta, no según la `.duckdb`. Si mueves el proyecto, se vuelve a ejecutar la ingesta (segundos) |

## 3. Cambios por módulo

### `config/db.py` (nuevo)
```python
@lru_cache(maxsize=4)
def get_connection(path: str) -> duckdb.DuckDBPyConnection:
    return duckdb.connect(path, read_only=True)

def query(sql: str, params: dict | None = None) -> list[dict]:
    cur = get_connection(Settings.DB_PATH).cursor()   # un cursor por consulta
    try:
        rel = cur.execute(sql, params or {})
        ...
    finally:
        cur.close()
```
Comprueba una vez por ruta que el umbral de `schema_meta` coincide con `Settings.DELAY_THRESHOLD_MINUTES` y registra un aviso si no.

### `data/data_ingestion.py`
- Nueva `build_schema(con, parquet_path, threshold)`:
  - `CREATE VIEW flights AS SELECT * FROM read_parquet('<ruta absoluta>')`
  - Tablas: `agg_airport`, `agg_airline`, `agg_route` (con distancia media), `agg_month`, `agg_hour`, `agg_causes`, `schema_meta`.
- `setup_analytical_db()` borra la `.duckdb` antigua y llama a `build_schema()`.

### `tools/analytical_tools.py`
- Las 6 tools generales leen de su `agg_*`. Mismos campos, mismo orden, mismos redondeos.
- `get_flight_historical_stats` y `get_cascade_risk_context` siguen sobre `flights`.
- `_query` local se elimina → `config.db.query`.

### `tools/disruption_tools.py`
- Sin cambios de consulta; `_query` local → `config.db.query`.

### `agents/analytical_agent.py`
- `_lookup_route_distance` lee `agg_route` vía `config.db.query`.

### `backend/app/services/routes_service.py`
- Lee los pares origen-destino de `agg_route` vía `config.db.query`.

### `tests/conftest.py`
- `_test_database` llama a `build_schema()` con la muestra en lugar de su propio `CREATE TABLE`.

### `scripts/benchmark_tools.py` (nuevo)
- Ejecuta cada tool 5 veces contra la BD real y muestra la mediana en ms en una tabla.

### Tests nuevos (`tests/unit/test_schema_equivalence.py`)
- Para cada agregado, compara su resultado con la consulta original sobre `flights` (la vista) en la muestra. Garantiza que el cambio no altera ningún valor.
- `config/db.py`: un cursor por consulta y aviso si el umbral no coincide.

## 4. Contratos
Sin cambios: mismas firmas `@tool` y mismo JSON.

## 5. Plan de pruebas
1. **Antes de tocar nada:** benchmark sobre la BD actual.
2. Implementación + `ruff check .` + suite completa.
3. Reconstruir la BD real con la ingesta, benchmark otra vez y comparar.
4. Validación manual tuya: una consulta en el chat.

## 6. Despliegue / migración
- `venv\Scripts\python data\data_ingestion.py` (lo ejecuto yo). La `.duckdb` antigua de 2,2 GB se sustituye por una de pocos MB.
- Tú borras `backend\data\Flight_Delay.parquet` y los `__pycache__` de `backend\` (te paso los comandos). Antes de borrar compruebo que nadie los usa.
- Marcha atrás: volver al commit anterior y ejecutar la ingesta antigua.

## 7. Estimación de complejidad
- Nº aproximado de tareas: 11
- Mayor incertidumbre: rendimiento de las consultas filtradas sobre la vista frente a la tabla (lo dirá el benchmark).
