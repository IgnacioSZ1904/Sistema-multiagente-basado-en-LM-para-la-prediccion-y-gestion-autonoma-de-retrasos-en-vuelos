# Análisis: B4-datos-vista-agregados

## 1. Petición original
> B4 (D3-B) del backlog: "`VIEW` sobre Parquet, tablas agregadas (ruta, aeropuerto, aerolínea), conexión compartida y borrar el Parquet duplicado de `backend/`."

## 2. Objetivo
Que las consultas de los agentes respondan en milisegundos y que el proyecto ocupe menos disco, sin cambiar lo que devuelve cada tool. De paso, unificar el acceso a la base de datos en un solo módulo (pendiente desde B1, P2).

## 3. Estado actual del proyecto

### 3.1 Cómo están hoy los datos
```
data/Flight_Delay.parquet (772 MB)
        │  data/data_ingestion.py: CREATE TABLE flights AS SELECT * FROM read_parquet(...)
        ▼
data/analytical_db.duckdb (2,2 GB)  ← copia completa: 30,1 M filas
        ▲
        │ cada tool abre su propia conexión read_only en cada llamada
tools/analytical_tools.py::_query     tools/disruption_tools.py::_query
agents/analytical_agent.py::_lookup_route_distance (≈480 ms, medido en 06-prediccion-ml-real)
backend/app/services/routes_service.py
data/train_delay_model.py
```
Además, `backend/data/Flight_Delay.parquet` es una **segunda copia** de 772 MB que nadie usa.

### 3.2 Conceptos para entender las opciones
- **Tabla vs. vista.** Una *tabla* guarda los datos dentro de la `.duckdb`. Una *vista* (`CREATE VIEW flights AS SELECT * FROM read_parquet(...)`) solo guarda la consulta: los datos se leen del Parquet en cada uso. Parquet ya es un formato columnar comprimido, así que DuckDB lo consulta casi igual de rápido y no hay que duplicarlo.
- **Tabla agregada (o "materializada").** Un resumen precalculado: en vez de recorrer 30 M de filas para "retraso medio por aeropuerto", se guarda una tabla con una fila por aeropuerto. Las consultas generales pasan de recorrer millones de filas a leer decenas.
- **Conexión compartida.** Abrir una conexión DuckDB tiene un coste (abrir fichero, leer catálogo). Hoy se paga en cada llamada a una tool. Lo habitual es abrir una vez por proceso y pedir un *cursor* por consulta: el cursor es barato y permite usarla desde varios hilos (FastAPI ejecuta los endpoints síncronos en un pool de hilos; una conexión DuckDB no debe usarse a la vez desde dos hilos, un cursor por consulta sí).

### 3.3 Qué consulta cada tool
| Tool | Tipo de consulta | ¿Se beneficia de un agregado? |
|---|---|---|
| `get_top_delay_airports` / `_airlines` / `_routes` | Agrupa los 30 M de filas | Sí, mucho |
| `get_delay_by_month` / `_by_hour` / `get_delay_causes_breakdown` | Agrupa los 30 M de filas | Sí, mucho |
| `_lookup_route_distance` (agente) | Media de distancia por ruta | Sí (tabla ruta → distancia) |
| `get_flight_historical_stats`, `get_cascade_risk_context`, las 3 de disrupción | Filtran por ruta/aeropuerto/mes/hora concretos | Poco: filtros selectivos, ya son rápidos |
| `routes_service` (explorador) | `DISTINCT` origen-destino | Sí (misma tabla de rutas) |

### 3.4 Tests
Desde B3, `tests/conftest.py` crea una DuckDB temporal con `CREATE TABLE flights` desde la muestra. Si las tools pasan a leer tablas agregadas, la BD de prueba también tiene que crearlas.

## 4. Alcance
### Dentro de alcance
- Módulo único de acceso a datos (conexión compartida + `query()`), usado por todas las tools, el agente y `routes_service`.
- Esquema: `flights` como vista sobre Parquet + tablas agregadas.
- Una sola función que construye ese esquema, usada por `data_ingestion.py` y por `conftest.py`.
- Medir la latencia de cada tool antes y después.
- Comandos para borrar `backend/data/Flight_Delay.parquet` y los `__pycache__` huérfanos de `backend/`.

### Fuera de alcance
- Cambiar lo que devuelve cada tool (mismos campos y valores).
- `train_delay_model.py`: seguirá leyendo `flights` (la vista funciona igual) → se revisa en B7.
- Reorganizar carpetas a `src/` → B5.

## 5. Riesgos y dependencias
| Riesgo | Probabilidad | Impacto | Mitigación |
|---|---|---|---|
| Un agregado dé un valor distinto al cálculo original (redondeos, nulos) | Media | Alto | Test que compara, sobre la muestra, cada tool con agregado frente a la consulta original |
| La vista sea más lenta que la tabla en consultas filtradas | Media | Medio | Se mide antes/después (P5); si empeora, opción (c) de P1 |
| Hay que reconstruir `analytical_db.duckdb` en tu PC | Segura | Bajo | Un paso: `python data/data_ingestion.py` (lo ejecuto yo) |
| Usar una conexión desde varios hilos | Media | Alto | Un cursor por consulta (ver 3.2) |

## 6. Preguntas abiertas (decisiones tuyas)
- [x] **P1. ¿Dónde viven los datos base?** (a) Seguir copiando todo a una tabla (2,2 GB). (b) **Vista sobre el Parquet** + agregados como tablas (la `.duckdb` pasa a pesar pocos MB). (c) Tabla base + agregados (más rápido en filtros, sin ahorro de disco). *Recomiendo (b)*: elimina la duplicación; si la medición muestra que los filtros empeoran de forma notable, pasamos a (c). → **Decidido: (b).**
- [x] **P2. ¿Qué agregados?** (a) Solo los de las consultas generales: aeropuerto, aerolínea, ruta (con distancia y nº de vuelos), mes, hora y causas. (b) Además un "perfil de vuelo" por aerolínea + ruta + mes + hora para `get_flight_historical_stats`. *Recomiendo (a)*: (b) añade una tabla grande para una consulta que ya filtra bien; se puede añadir después si la medición lo justifica. → **Decidido: (a).**
- [x] **P3. Módulo de acceso a datos.** (a) `config/db.py` (junto a `settings.py`) con `get_connection()` cacheada y `query(sql, params)` con un cursor por llamada; los dos `_query` de las tools desaparecen. (b) Mantener un `_query` por fichero. *Recomiendo (a)*: un único sitio para conexión, parámetros y errores. → **Decidido: (a).**
- [x] **P4. ¿Cómo se construye el esquema?** (a) Función `build_schema(con, parquet_path)` en `data/data_ingestion.py`, que llaman la ingesta y `conftest.py` (una sola definición). (b) SQL duplicado en ambos sitios. *Recomiendo (a)*: si cambia un agregado, los tests lo usan automáticamente. → **Decidido: (a).**
- [x] **P5. Medición.** (a) Script `scripts/benchmark_tools.py` que mide cada tool (mediana de 5 ejecuciones) contra la BD real, antes y después; los resultados van al devlog. (b) Sin medir. *Recomiendo (a)*: es la prueba de que el cambio mejora algo, y una tabla antes/después luce en el README. → **Decidido: (a).**

## 7. Criterios de aceptación
- [x] Todas las tools devuelven lo mismo que antes (test de equivalencia sobre la muestra).
- [x] Las consultas generales bajan de forma medible (tabla antes/después).
- [x] `analytical_db.duckdb` deja de duplicar el dataset (P1-b).
- [x] No queda ningún `duckdb.connect` fuera del módulo de acceso a datos (salvo la ingesta y el entrenamiento).
- [x] Suite completa y `ruff check .` en verde.
