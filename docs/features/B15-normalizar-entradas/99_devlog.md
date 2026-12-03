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

## 01-12-2026 · T3–T6 (detección de inventos, tool, bucle ReAct y prompt)

### Cambios
- **`normalization.py`:**
  - `grounded_in_query(texto, campo)` (P7) busca si hay *alguna* mención de mes (nombres o abreviaturas ES/EN, `14/03`, `2023-07`) o de hora (`13:00`, `16h`, `11 PM`, `a las 7`, `de la tarde`, `mediodía`). En los 35 casos de vuelo de B10 coincide exactamente con los campos esperados (hay un test que lo comprueba sobre `evals/dataset.jsonl`).
  - `normalize_tool_args(tool, args, texto)` normaliza las dos tools de vuelo y devuelve notas para el log.
    - Un mes o una hora que la consulta no menciona se **descarta** (no da error).
    - Un valor mencionado pero inválido (`month=0` con «enero» en la consulta) da error.
    - `get_cascade_risk_context` sigue exigiendo el mes.
- **`get_flight_historical_stats`:**
  - `month` y `scheduled_dep` pasan a ser opcionales y `scheduled_dep` es ahora texto `"HH:MM"`.
  - El SQL usa `($month IS NULL OR Month = $month)` y lo mismo para la hora.
  - Devuelve `scope: "vuelo" | "ruta"`.
  - Vuelve a convertir mes y hora dentro de la tool, por si se invoca sin pasar por el agente.
- **`analytical_agent.py`:**
  - El bucle normaliza antes de `invoke`. Si falla, el LLM recibe un `ToolMessage` «Error de validación… Opciones válidas: …» y la llamada no entra en `tool_results`.
  - Las llamadas que coinciden tras normalizar (`SW` y `WN`) no se ejecutan dos veces.
  - Si el supervisor aporta `flight_context`, no se contrasta con el texto (esos datos ya son fiables).
  - Un resultado con `scope: "ruta"` se guarda en `analytics_result.route_historical_stats` (campo nuevo en `AnalyticsResult`) y no en `flight_historical_stats`, así que no dispara la predicción de retraso.
  - `_derive_flight_context` solo crea el contexto con los 5 campos y convierte `"HH:MM"` a HHMM. Se elimina `_coerce_int`, porque ahora lo cubren `parse_month` y `parse_time`.
- **Prompt:**
  - Bloque «Formato de los argumentos»: código o nombre de aerolínea, «Ciudad, ST» o IATA, `"HH:MM"` y omitir lo que no esté en la consulta.
  - Regla 5: corregir con las opciones del error de validación.
  - La tool de vuelo ya no exige los 5 datos: aerolínea + origen + destino basta para consultar la ruta.
- **Tests:**
  - `test_normalization.py`: detección de inventos y `normalize_tool_args`.
  - `test_analytical_tools.py`: `scope` y formatos equivalentes de hora.
  - `tests/integration/test_react_loop_normalization.py` (nuevo): bucle con tools reales y un LLM simulado que repite los errores de B10 (`SW`/ORD/`12`, «Dallas» ambiguo, `month=0, scheduled_dep=0` en una parcial…).
  - Los tests existentes pasan la hora como `"14:00"`.

### Decisiones durante la ejecución
- **Consultas de ruta separadas de las de vuelo:** el resultado de ruta va en `route_historical_stats` para no tocar la semántica de `flight_historical_stats`, que usan la predicción heurística, el ML y el agente de disrupción.
- **El prompt crece unas 120 palabras.** Es un coste de tokens por llamada a tener en cuenta en B16.
- **La firma `scheduled_dep: str` la valida Pydantic al invocar la tool:** si alguien la llama directamente con un entero, falla. Desde el agente nunca pasa, porque la normalización entrega siempre `"HH:MM"`.

### Verificación (nube)
- pytest: 522 passed y 1 fallo ajeno (`test_openapi_contract`, por la falta de `frontend/` en la nube). ruff: OK.

## 01-12-2026 · T7–T10 (lookup IATA, dataset de formatos, CLI de evaluación y README)

### Cambios
- **`scripts/build_airport_lookup.py`:**
  - Descarga `L_AIRPORT` de BTS (o lo lee con `--input`), toma la ciudad (la parte anterior a «:»), filtra a las ciudades de la BD y escribe `src/sgida/data/airports_iata.csv`.
  - Informa de cuántas ciudades de la BD se quedan sin código.
  - Tests de análisis y filtrado con un CSV de ejemplo.
  - **Lo ejecuta Ignacio**, porque transtats está bloqueado desde la nube.
- **`evals/dataset_formatos.jsonl`** (15 casos, bloque `formatos`):
  - Vuelos reales de `evals/candidates.jsonl`, escritos con IATA (EWR, RSW, DFW, MEM, LGB, JFK, CMH, HNL, KOA, SFO, LAX, DAL, PHL, BGR, ECP, MDW, LGA), nombres comerciales, ciudades sin estado y horas «8 PM», «7 de la tarde», «20h», «7 a.m.», «19.00» y «11:00 AM».
  - Incluye la distinción DAL/DFW (fo-11).
  - Sin ciudades ambiguas: ese caso lo cubren los tests unitarios, porque el comportamiento correcto (no elegir) no encaja con la métrica de extracción.
  - 6 casos están marcados `full`.
- **Evaluación:**
  - `--dataset {main,formatos}`.
  - `--tag`: el fichero pasa a ser `<modelo>@<tag>_<etapa>.jsonl`. `--dataset formatos` añade «formatos» a la etiqueta, así que nunca se mezcla con los runs del dataset principal.
  - `gold` y `report` leen los dos datasets.
  - El informe añade la columna `formatos` a la tabla por bloque.
  - El bloque `formatos` cuenta como vuelo completo y queda fuera del reparto 20/8/10/7/5.
- **README:** opciones de `run` y una sección 8 sobre la normalización y el script del lookup.

### Para medir el «antes» del dataset de formatos
El código de B10 no tiene `--dataset`. Para medirlo sin la normalización hay que traer **solo** la evaluación de B15 a la rama de B10 de forma temporal (ver la respuesta del hilo del 01-12).

### Verificación (nube)
- pytest: 529 passed y 1 fallo ajeno (`test_openapi_contract`, por la falta de `frontend/` en la nube). ruff: OK.
- Pendiente en tu PC: pytest completo (con `frontend/`) después de generar `airports_iata.csv`.

## 01-12-2026 · Lookup IATA generado (PC de Ignacio)
- El primer intento falló porque BTS sirve el CSV en Windows-1252 (byte 0xCD = «Í»). Se añadió `decode_lookup` (UTF-8 y, si falla, cp1252) con su test.
- Resultado: 6.945 aeropuertos en BTS, de los que se conservan **653 códigos que cubren 381 de las 382 ciudades** de la BD.
- La única que falta es `CONCORD, NC`, que es una variante en mayúsculas de `Concord, NC` (JQF y USA) que trae el propio dataset. Su impacto es despreciable, pero los vuelos guardados con esa grafía no se encuentran al consultar «Concord, NC». Se anota como dato sucio para un posible B de limpieza de datos.
- Los 17 códigos IATA de `evals/dataset_formatos.jsonl` se traducen a la ciudad esperada (comprobado contra el CSV generado).
- pytest en el PC: 546 passed. ruff: OK.

## 01-12-2026 · Decisión: medir el «antes» de los casos de formatos (A)
- Ignacio elige medir antes y después. El «antes» se lanza en `main` (sin B15 en el agente), trayendo temporalmente solo `src/sgida/evaluation` y `evals/dataset_formatos.jsonl` desde la rama de B15. Se lanza con `--dataset formatos --tag antes` y el fichero queda como `<modelo>@antes-formatos_extraction.jsonl`.
- El «después» se lanza en la rama de B15 con `--dataset formatos --tag b15` y queda como `<modelo>@b15-formatos_extraction.jsonl`.

## 03-12-2026 · Cierre (T11–T12)
- **Decisión de Ignacio:** cerrar B15 sin runs propios. Desde el merge, main ya incluye B11 y B16, así que un «después» medido ahora no aislaría el efecto de B15.
- **Evidencia que queda:** la etapa full de B10 se midió con B15 (ver el devlog de B10). Con qwen3:1.7b, la extracción exacta sube del 64 % al 82 % y la seguridad del 33 % al 67 %. Con gpt-oss-120b y 20b, 100 %.
- El dataset de formatos (`--dataset formatos`) se mide en la tanda final, junto al resto de evolutivos.
- Pendiente conocido: `CONCORD, NC` (dato sucio), para un posible evolutivo de limpieza de datos.

**B15 cerrado.**
