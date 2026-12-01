# Análisis: B15-normalizar-entradas

## 1. Petición original
> Backlog B15 (auditoría, 30-11-2026): «normalizar entradas». Normalizar y validar en código las entradas antes de llamar a las tools del agente analítico, a partir de los hallazgos de B10.

## 2. Objetivo
Hoy el LLM escribe los argumentos de las tools (aerolínea, ciudades, mes, hora) y el código los usa tal cual en el SQL. Si el modelo se equivoca de formato, la consulta devuelve «sin datos» o datos de otro vuelo, y nadie se entera. B15 añade una capa determinista que traduce lo que el LLM entiende (nombres, códigos IATA, «13:00») al formato exacto de la BD, y rechaza con un mensaje útil lo que no puede resolver o lo que el LLM se ha inventado. Así la calidad depende menos del modelo, que es justo lo que pide D2: usar modelos pequeños en local.

## 3. Estado actual del proyecto

### Evidencia de B10 (runs de extracción del 30-11, 50 casos por modelo)
Fallos de formato y de invención en los bloques `vuelo_completo` (20), `parcial` (8) y `redaccion` (7: inglés, IATA, erratas):

| Modelo | Aerolínea | Ciudad | Hora | Inventa en parciales |
|---|---|---|---|---|
| gpt-oss-120b | – | – | – | – |
| gpt-oss-20b | Southwest → `SW` (×3), JetBlue → `JB` | `DFW`, `FLL` sin traducir | – | `month=0`, `scheduled_dep=0` (2 casos) |
| qwen3:1.7b | American → `AM`, Frontier → `FR`, JetBlue → `JL`, Delta → `AA` | Dallas/Fort Worth → `Dallas, TX`; `DFW`, `FLL` | 13:00 → `130`, 05:00 → `5`, 23:00 → `23`, 18:00 → `180`, 14:00 → `120` | `month=1/12`, `scheduled_dep=830/1430` (3 casos) |

Algunos de estos errores no se pueden arreglar en código y quedan fuera de alcance:
- **Delta → `AA`:** es otro código válido, no un error de formato.
- **20:00 → `830`, «12 ago» → mes 12:** son valores equivocados con un formato correcto, y la consulta sí menciona una hora o un mes.

Los errores 400 y los casos en que gpt-oss no llama a ninguna tool vienen del límite de tokens (devlog de B10) y **no son alcance de B15**.

El bloque `redaccion` ya cubre IATA y nombres comerciales, pero solo con 7 casos; por eso P8 añade más.

### Código afectado
- `src/sgida/tools/analytical_tools.py`: 8 tools. Solo dos reciben datos de vuelo:
  - `get_flight_historical_stats(airline, origin, destination, month, scheduled_dep)`
  - `get_cascade_risk_context(origin, month, dep_hour, delay_minutes)`
  
  El SQL ya está parametrizado (B1), pero compara por igualdad exacta (`OriginCityName = $origin`): `Dallas, TX` no encuentra `Dallas/Fort Worth, TX`, y no salta ningún error.
- `src/sgida/agents/analytical_agent.py`:
  - `_run_react_loop` invoca `tool_fn.invoke(tool_args)` con los argumentos en crudo y guarda esos argumentos crudos en `tool_results`.
  - `_derive_flight_context` construye el `FlightContext` a partir de esos argumentos. Ese contexto alimenta la predicción ML, el agente de disrupción y la métrica de extracción de B10, así que un error de formato se propaga a todo el grafo.
  - `_coerce_int` ya parchea un caso (`"0700"` → 700). Es el único arreglo que existe hoy.
- `src/sgida/prompts/analytical_prompt.py`: explica cuándo usar cada tool, pero no fija formatos. La firma de la tool pide HHMM como `int`, un formato poco natural para un LLM.
- `src/sgida/tools/disruption_tools.py`: recibe los mismos campos, pero desde `FlightContext`. Si este ya llega normalizado, se beneficia sin cambios.
- La BD (Parquet) solo tiene nombres de ciudad (`OriginCityName`), **no** códigos IATA: traducir `DFW` exige una tabla externa.

### Tests existentes
`tests/integration/test_analytical_agent.py` (con un LLM simulado), `tests/unit/test_react_loop_repeated_tools.py` y los tests de evaluación de B10. pytest: 404 passed.

## 4. Alcance
### Dentro de alcance
- Módulo de normalización y validación de los argumentos de las tools de vuelo: aerolínea, origen y destino, mes, hora y `dep_hour`.
- Aplicarlo antes de ejecutar la tool y usar los argumentos **ya normalizados** en `tool_results` y en `FlightContext`.
- Devolver al LLM un error útil, con sugerencias, cuando un valor no se resuelve o se detecta inventado.
- Ajustar el prompt y la firma de las tools a lo que decidas en las preguntas abiertas.
- Tests unitarios de cada normalizador y tests de integración del bucle.
- Casos de evaluación nuevos para medir B15 con el arnés de B10 (ver P7).

### Fuera de alcance
- Los errores 400 y los turnos sin tools de gpt-oss, que son del límite de tokens (B10).
- Un flujo conversacional para pedir al usuario el dato que falta (encaja mejor en B6/B12).
- Las tools exploratorias, que solo reciben `limit`.
- Vuelos de otras regiones (B22).

## 5. Riesgos y dependencias
| Riesgo | Probabilidad | Impacto | Mitigación |
|---|---|---|---|
| Normalizar «demasiado» y convertir un error en un dato falso (p. ej. `AM` → AA) | Media | Alto | Mapear solo los casos inequívocos. Lo ambiguo se rechaza con sugerencias |
| Ciudad ambigua (`Dallas` → `Dallas, TX` o `Dallas/Fort Worth, TX`; `Chicago` agrupa ORD y MDW) | Alta | Medio | Si hay varias coincidencias, error con las opciones, nunca elegir una |
| Comparar B15 con B10 de forma injusta si se cambia el dataset de B10 | Media | Alto | No tocar `evals/dataset.jsonl`. Los casos nuevos van en un bloque o fichero aparte |
| Fusionar antes de que acaben los runs «antes» de B10 | Baja | Alto | Rama `feature/B15-normalizar-entradas` sin fusionar hasta cerrar B10 |
| Los errores devueltos al LLM alargan el bucle ReAct (más turnos y tokens) | Media | Bajo | Un solo reintento (regla 3 del prompt) y mensajes cortos |

## 6. Preguntas abiertas
**Resueltas por Ignacio (30-11-2026): 1B, 2A, 3B, 4B, 5B, 6B, 7 sí, 8A.**

Cada pregunta trae una recomendación (★).

- [x] **P1. Dónde normalizar.**
  - A) Dentro de cada tool. Es lo más simple, pero `tool_results` y `FlightContext` seguirían con los valores crudos.
  - ★B) Una capa central (`sgida/tools/normalization.py`) que el bucle ReAct llama antes de `invoke`. Guarda los argumentos normalizados y un único punto se encarga de testear, registrar en el log y medir.
  - C) Un `args_schema` de Pydantic por tool. Valida dentro de LangChain, pero tiene el mismo problema de los argumentos crudos que A y añade más código repetitivo.
- [x] **P2. Qué hacer si un valor no se puede resolver.**
  - ★A) Devolver un `ToolMessage` de error con sugerencias («`SW` no existe; ¿quisiste decir WN (Southwest)?») para que el LLM corrija en el siguiente turno.
  - B) Ejecutar igualmente y dejar el «sin datos», como hoy.
  - C) Abortar el agente.
- [x] **P3. Aerolíneas.**
  - A) Aceptar códigos válidos de la BD y nombres comerciales («Southwest», «JetBlue Airways»), y rechazar el resto.
  - ★B) Lo mismo que A, más una lista cerrada de códigos erróneos inequívocos (`SW`→WN, `JB`→B6, `FR`→F9). `AM` (Aeroméxico) y `JL` (Japan Airlines) son aerolíneas reales, así que se rechazan con sugerencia y no se mapean.
- [x] **P4. Códigos IATA → ciudad.**
  - A) Una tabla manual con los ~50 aeropuertos principales.
  - ★B) Generar la tabla a partir del lookup oficial de BTS (`L_AIRPORT`, formato «DFW → Dallas/Fort Worth, TX: …»), filtrada a las ciudades que existen en la BD y versionada en el repo como CSV. Usa la misma fuente que los datos, la cobertura es completa y se puede reproducir con un script.
  - C) Volver a ingerir el Parquet con las columnas `Origin`/`Dest` (si el CSV original las trae). Es más invasivo, porque toca B4 y la BD.
  
  En todas las opciones, el nombre parcial (`Dallas`) se resuelve por coincidencia contra las ciudades de la BD, con el error ambiguo descrito en §5.
- [x] **P5. Hora de salida.**
  - A) Mantener `int` HHMM y aplicar una heurística (< 24 ⇒ ×100). Arregla `5` y `23`, pero **no** `130` (que podría ser la 01:30).
  - ★B) Cambiar la firma a texto `"HH:MM"`, que es el formato natural para el LLM, y parsear en código. Acepta también «1300», «1:30 PM» y `int`. Internamente se sigue guardando HHMM, así que el SQL y el ML no cambian.
- [x] **P6. Consultas parciales (el LLM inventa el mes o la hora).**
  - A) Solo validar rangos (mes 1-12, hora 0-2359, rechazar `0`). No detecta los inventos plausibles de qwen (`830`, `1430`).
  - ★B) A, más hacer `month` y `scheduled_dep` **opcionales** en `get_flight_historical_stats`: sin ellos, agrega toda la ruta (responde bien a «¿suelen retrasarse los AA MIA-JAX?»). Ese caso no se trata como vuelo concreto, así que no genera `FlightContext` ni predicción ML. Encaja con lo que espera el gold de B10.
  - C) A, más un flujo que pregunte al usuario (fuera de alcance, ver §4).
- [x] **P7. Detectar invenciones comparando con el texto de la consulta.** Si la consulta no menciona ningún mes ni hora (expresión regular para meses ES/EN, fechas y «a las HH»), descartar el valor que ponga el LLM. Es la única forma determinista de detectar los inventos de qwen.
  - ★Sí, como comprobación conservadora: solo descarta cuando el texto no tiene **ninguna** mención.
  - No.
- [x] **P8. Cómo medir B15.**
  - ★A) Comparar con los mismos 50 casos de B10 (comparación limpia) y añadir un **fichero aparte** con ~15 casos de formatos «reales» (IATA, nombres comerciales, «1:30 PM», nombres parciales) que se ejecute antes y después.
  - B) Solo los 50 casos de B10.

## 7. Criterios de aceptación
- [ ] Con los mismos runs de B10, en el bloque `vuelo_completo`, 0 errores de formato en aerolínea, ciudad y hora atribuibles a la normalización, en los tres modelos.
- [ ] En el bloque `parcial`, `no_invention` del 100 % en los tres modelos (hoy: gpt-oss-20b 2 fallos, qwen3 3 fallos).
- [ ] En el fichero nuevo de casos de formato, una extracción exacta de al menos el 90 % con qwen3:1.7b.
- [ ] Ningún valor ambiguo se resuelve en silencio: hay tests de `Dallas`, `Chicago`, `AM` y `JL`.
- [ ] `FlightContext` y `tool_results` contienen siempre los valores normalizados.
- [ ] pytest completo en verde y ruff OK. Sin regresiones en el bloque `general` ni en `seguridad`.
