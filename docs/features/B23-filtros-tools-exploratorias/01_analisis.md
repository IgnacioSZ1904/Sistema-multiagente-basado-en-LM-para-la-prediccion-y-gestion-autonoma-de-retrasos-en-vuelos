# Análisis: B23-filtros-tools-exploratorias

## Problema

Las 6 tools exploratorias leen tablas `agg_*` con **un solo nivel de agrupación** (por aeropuerto, por aerolínea, por ruta, por mes, por hora, causas totales). No admiten filtros, así que el sistema no puede responder:

- «¿Qué tal va B6 (la peor aerolínea) en diciembre?» → haría falta *aerolínea = B6, mes = 12*.
- «¿A qué horas hay más retraso en el peor aeropuerto?» → *horas filtradas por origen*.
- «Causas de retraso de American» o «aeropuertos con más retraso en agosto».

Hoy el LLM no tiene con qué contestar la segunda parte de una consulta encadenada (prueba manual del 03-12: solo respondió la primera parte). También afecta a consultas simples con un filtro («horas con más retraso en Atlanta»).

## Situación actual

| Tool | Tabla | Agrupa por |
|---|---|---|
| `get_top_delay_airports` | `agg_airport` | origen |
| `get_top_delay_airlines` | `agg_airline` | aerolínea |
| `get_top_delay_routes` | `agg_route` | origen + destino |
| `get_delay_by_month` | `agg_month` | mes |
| `get_delay_by_hour` | `agg_hour` | hora |
| `get_delay_causes_breakdown` | `agg_causes` | (una fila) |

Las tablas las crea `pipeline/ingestion.py::build_schema` (B4). La vista `flights` (30 M de filas en Parquet) solo la usa la tool de vuelo concreto. B4 bajó el tiempo total de las tools de 1.647 a 179 ms justo gracias a los agregados.

## Preguntas

### P1. ¿Qué filtros admite cada tool?

Ignacio pidió aeropuerto, aerolínea y mes. No todos tienen sentido en todas (filtrar el top de aerolíneas por aerolínea no aporta nada):

| Tool | Filtros propuestos |
|---|---|
| top aeropuertos | aerolínea, mes |
| top aerolíneas | aeropuerto (origen), mes |
| top rutas | aerolínea, aeropuerto (origen), mes |
| por mes | aerolínea, aeropuerto |
| por hora | aerolínea, aeropuerto, mes |
| causas | aerolínea, aeropuerto, mes |

- **A (recomendada):** esta tabla. Todos los filtros son opcionales; sin filtros, cada tool se comporta igual que hoy.
- B: los tres filtros en todas las tools (más simple de explicar, pero hay combinaciones sin sentido y esquemas más largos).
- C: añadir también año (2018-2023) y destino. Más potente, más tokens; se puede dejar para más adelante.

### P2. ¿De dónde salen los datos filtrados?

- A: consultar la vista `flights` cuando hay filtros. Lo más simple, pero recorre el Parquet: rápido si se filtra por origen o mes (el Parquet está ordenado así), lento por aerolínea (se recorren los 30 M de filas, del orden de 1-2 s por llamada en tu PC).
- **B (recomendada):** dos tablas agregadas más finas, calculadas una vez en la ingesta:
  - `agg_cube_route`: por aerolínea, origen, destino y mes (sirve a aeropuertos, aerolíneas, rutas, por mes y causas);
  - `agg_cube_hour`: por aerolínea, origen, mes y hora (sirve a por hora).
  Las tools sumarían sobre ellas con `WHERE` opcionales. Se mantiene el rendimiento de B4 (milisegundos). Coste: hay que regenerar la base de datos con `sgida-ingest` en tu PC y la `.duckdb` crece (estimo decenas de MB; se mide al generarla).
- C: B, pero sustituyendo también las `agg_*` actuales por las nuevas tablas. Menos tablas, pero toca `routes_service` (el explorador de rutas del frontend). Mejor dejarlo para otro momento.

### P3. ¿Cómo se normalizan los valores de los filtros?

- **A (recomendada):** reutilizar la capa de B15 (`normalize_airline`, `normalize_city`, `parse_month`) dentro de `normalize_tool_args`. El LLM puede escribir «JetBlue», «JFK» o «diciembre», y si el valor no existe recibe el mismo error con sugerencias que ya funciona en la tool de vuelo.
- B: aceptar solo códigos exactos. Más simple, pero repetiría los fallos que B15 resolvió.

### P4. ¿Qué devuelve una consulta con pocos datos?

Con filtros, algunos grupos tendrán pocos vuelos (una aerolínea en un aeropuerto pequeño en un mes) y la media no significa nada.

- **A (recomendada):** mínimo de vuelos por grupo (por ejemplo 30, como en la tool de vuelo) y, si no queda nada, `{"error": "Sin datos suficientes…"}` con los filtros aplicados.
- B: devolver todo con el número de vuelos y que el LLM decida.

### P5. ¿La respuesta repite los filtros aplicados?

Lección del arreglo de hoy: si la salida no dice a qué se refiere, comunicación no sabe explicarlo.

- **A (recomendada):** el JSON incluye `filters` (por ejemplo `{"airline": "B6", "month": 12}`), y `_assemble_analytics_result` conserva las llamadas repetidas a la misma tool (por ejemplo, top aerolíneas sin filtro y después por mes de B6), igual que se hizo con las rutas.
- B: solo los datos.

### P6. Tokens

Cada filtro añade un argumento al esquema que ve el LLM. Con la tabla de P1, el esquema de las 6 exploratorias pasaría de ~1.370 a unos ~2.000 caracteres (estimación; se mide). Es el precio de que funcionen las encadenadas.

- **A (recomendada):** aceptarlo, con descripciones de una línea, y subir el tope de `test_prompt_sizes.py` con el valor medido.
- B: filtros solo en por mes y por hora (los casos de los ejemplos). Menos tokens, menos cobertura.

### P7. ¿Cómo se prueba?

- **A (recomendada):**
  - tests unitarios con DuckDB en memoria (los agregados nuevos, cada filtro y el mínimo de vuelos);
  - tests de normalización de los filtros;
  - 3 o 4 consultas nuevas en el dataset (bloque `encadenada` y consultas con un filtro);
  - tu prueba manual con las dos consultas de hoy.
  La medición con el eval va a la tanda final, como el resto.
- B: solo tests unitarios.

## Riesgos

- La `.duckdb` hay que regenerarla (P2B). Si no se regenera, las tools filtradas fallarían: `_check_schema` puede avisar, como ya hace con el umbral de B4.
- Más argumentos = más ocasiones de que el LLM invente un filtro que la consulta no pide. Se mitiga con la regla de B15 de no inventar (`grounded_in_query`).

## Recomendación

1A, 2B, 3A, 4A, 5A, 6A y 7A.
