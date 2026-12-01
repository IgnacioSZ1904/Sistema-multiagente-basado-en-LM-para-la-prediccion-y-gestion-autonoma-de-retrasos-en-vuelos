# Planificación: B15-normalizar-entradas

Decisiones de partida (01_analisis §6): 1B, 2A, 3B, 4B, 5B, 6B, 7 sí, 8A.

## 1. Enfoque técnico

Entre «el LLM pide una tool» y «la tool se ejecuta» se añade un paso determinista:

```
LLM → tool_call(args crudos)
        │
        ▼
normalize_tool_args(nombre, args, texto_consulta)      ← NUEVO (P1B)
   ├─ OK    → args normalizados → tool.invoke → tool_results / FlightContext
   └─ error → ToolMessage «X no válido; ¿quisiste decir…?» → el LLM corrige (P2A)
```

- Solo afecta a las dos tools que reciben datos de vuelo: `get_flight_historical_stats` y `get_cascade_risk_context`. Las demás pasan sin tocar.
- `tool_results` guarda los argumentos **normalizados**. Así, `_derive_flight_context`, la predicción ML, el agente de disrupción y la métrica de B10 ven siempre valores válidos.
- Cada corrección se registra en el log (`origin 'DFW' → 'Dallas/Fort Worth, TX'`) para poder auditar qué arregla la capa.

## 2. Decisiones de diseño

### 2.1 Catálogo (qué valores son válidos)
`sgida/tools/catalog.py`:
- **Ciudades y aerolíneas válidas:** se leen de la BD una vez por proceso (`SELECT origin FROM agg_airport`, `SELECT airline FROM agg_airline`, con `lru_cache`). La BD es la fuente de verdad, así que no hay listas que se desactualicen.
- **IATA → ciudad (P4B):** `src/sgida/data/airports_iata.csv` (`iata,city`). Lo genera `scripts/build_airport_lookup.py` a partir del lookup oficial `L_AIRPORT` de BTS (`"DFW","Dallas/Fort Worth, TX: Dallas/Fort Worth International"` → `DFW,Dallas/Fort Worth, TX`), filtrado a las ciudades que existen en la BD. Se versiona en el repo.
  - BTS está bloqueado desde la nube, así que **el script lo ejecutas tú** (descarga + filtro, pocos segundos). Para los tests uso un CSV pequeño de prueba.
- **Aerolíneas (P3B):** un diccionario estático en `catalog.py`:
  - nombres comerciales en ES/EN («southwest», «american airlines», «jetblue»…) → código;
  - alias erróneos inequívocos: `SW`→WN, `JB`→B6, `FR`→F9.
  
  `AM` y `JL` **no** se mapean: son Aeroméxico y Japan Airlines.

### 2.2 Normalizadores (`sgida/tools/normalization.py`, funciones puras)
| Función | Acepta | Devuelve | Error si… |
|---|---|---|---|
| `normalize_airline` | `"wn"`, `"Southwest Airlines"`, `"SW"` | `"WN"` | No está en la BD ni en los alias. Sugiere la más parecida (`difflib`) y la lista de códigos |
| `normalize_city` | `"Dallas/Fort Worth, TX"`, `"dfw"`, `"Fort Lauderdale"` | `"Fort Lauderdale, FL"` | Ninguna coincidencia o varias (`"Dallas"` → `Dallas, TX` / `Dallas/Fort Worth, TX`). Lista las opciones; **nunca elige** |
| `parse_month` | `7`, `"07"`, `"julio"`, `"July"`, `"jul"` | `7` | Fuera de 1-12 (incluye `0`) |
| `parse_time` (P5B) | `"13:00"`, `"1300"`, `"1:30 PM"`, `"6 de la tarde"`, `"13h"`, `int` | `1300` (HHMM) | No se puede interpretar, o la hora es mayor que 23 o los minutos mayores que 59 |

Orden de búsqueda en `normalize_city`:
1. Coincidencia exacta, sin distinguir mayúsculas ni tildes.
2. Código IATA (3 letras).
3. Nombre sin estado (`"Denver"`), comparando la parte anterior a la coma.
4. Sugerencias por similitud, solo en el mensaje de error.

### 2.3 Firma de las tools
- `get_flight_historical_stats(airline, origin, destination, month: int | None = None, scheduled_dep: str | None = None)`:
  - `scheduled_dep` pasa a ser texto `"HH:MM"` (P5B).
  - `month` y `scheduled_dep` son opcionales (P6B). El SQL usa `($month IS NULL OR Month = $month)` y lo mismo para la hora: sin esos datos, agrega la ruta completa.
  - El JSON de salida añade `"scope": "vuelo" | "ruta"` para que el resto del sistema sepa qué se ha medido.
- `get_cascade_risk_context`: no cambia de firma. Se valida `dep_hour` (0-23) y se normalizan `origin` y `month`.
- `_derive_flight_context` solo crea `FlightContext` si están **los 5 campos**. Si no, la consulta es de ruta y no hay predicción ML, como espera el gold de B10.

### 2.4 Detectar inventos contra el texto (P7, conservador)
`grounded_in_query(texto, campo)` busca alguna mención:
- **Mes:** nombres de mes ES/EN (completos o abreviados), fechas `d/m`, `2023-07`.
- **Hora:** `HH:MM`, `HH h`, `a las N`, `N AM/PM`, `de la mañana/tarde/noche`.

Si el LLM da un mes o una hora y el texto **no tiene ninguna** mención de ese tipo, se descarta el valor (pasa a `None`) y se registra un aviso. No da error: la tool se ejecuta a nivel de ruta.

El texto que se revisa es el `HumanMessage` completo (consulta + `flight_context` del supervisor), para no descartar datos que vienen del contexto.

### 2.5 Prompt
El prompt `ANALYTICAL_REACT_SYSTEM_PROMPT` se amplía con tres reglas:
- Formatos: aerolínea como código o nombre, ciudad como «Ciudad, ST» o IATA, hora `"HH:MM"`.
- «Si la consulta no da mes u hora, **omítelos**; nunca pongas 0 ni un valor por defecto».
- Si una tool devuelve un error de validación, corrige el argumento con las sugerencias.

### 2.6 Evaluación (P8A)
- No se toca `evals/dataset.jsonl`.
- Nuevo fichero `evals/dataset_formatos.jsonl` con 15 casos en un bloque nuevo, `formatos`:
  - IATA en origen y destino;
  - nombres comerciales y alias erróneos;
  - horas «11 PM», «6 de la tarde», «05:00»;
  - ciudades sin estado y una ambigua.
- `sgida-eval run` gana dos opciones:
  - `--dataset`, que solo valida el reparto 20/8/10/7/5 con el dataset principal;
  - `--tag`, que añade un sufijo al fichero de salida (`<modelo>_<etapa>_b15.jsonl`) para **no pisar** los runs «antes».
- El informe compara antes y después por modelo.

## 3. Ficheros afectados
| Fichero | Cambio |
|---|---|
| `src/sgida/tools/catalog.py` | Nuevo: valores válidos (BD), alias de aerolíneas y carga del CSV IATA |
| `src/sgida/tools/normalization.py` | Nuevo: normalizadores, `grounded_in_query` y `normalize_tool_args` |
| `src/sgida/data/airports_iata.csv` | Nuevo, lo genera el script (lo ejecutas tú) |
| `scripts/build_airport_lookup.py` | Nuevo |
| `src/sgida/tools/analytical_tools.py` | Firma de `get_flight_historical_stats`, SQL con opcionales y `scope` |
| `src/sgida/agents/analytical_agent.py` | Llamada a la capa en el bucle; `_derive_flight_context` con los 5 campos; se elimina `_coerce_int` si deja de usarse |
| `src/sgida/prompts/analytical_prompt.py` | Reglas de formato y de no inventar |
| `src/sgida/evaluation/cli.py`, `runner.py`, `dataset.py` | `--dataset`, `--tag` y el bloque `formatos` |
| `evals/dataset_formatos.jsonl` | Nuevo (te lo paso para revisar) |
| `pyproject.toml` | Incluir el CSV como *package data* |
| README | Sección corta sobre la normalización |

## 4. Plan de pruebas
- **Unitarias, una por normalizador:** todos los casos reales de los runs de B10 (`SW`, `JB`, `JL`, `AM`, `FR`, `DFW`, `FLL`, `Dallas`, `130`, `5`, `23`, `180`, `120`, `0`) más casos límite (tildes, mayúsculas, `00:00`, `12 AM`).
- **`grounded_in_query`:** frases de pa-01…pa-08 (no deben pasar) y de vc/rd (sí deben pasar).
- **Integración (LLM simulado):**
  - el LLM pide `SW` → la tool se ejecuta con `WN` y el `FlightContext` lleva `WN`;
  - el LLM pide `Dallas` → `ToolMessage` de error, y en el siguiente turno corrige;
  - parcial sin hora → `scope: "ruta"` y sin `FlightContext`.
- **Tool con DuckDB en memoria:** el SQL con `NULL` en mes y hora agrega bien.
- **Regresión:** pytest completo y ruff.
- **Real (tú):** `sgida-eval run` con los tres modelos sobre los dos datasets, con `--tag b15`, **después** de terminar los runs «antes» de B10.

## 5. Orden y estimación
1. Catálogo + normalizadores + tests (el núcleo, ~40 %).
2. Integración en el agente, tools y prompt + tests (~30 %).
3. Script del lookup (lo ejecutas tú) y el dataset de formatos (lo revisas tú).
4. Opciones del CLI de evaluación.
5. Documentación y devlog.

Ninguna tarea necesita tu PC salvo la 3 y los runs reales.
