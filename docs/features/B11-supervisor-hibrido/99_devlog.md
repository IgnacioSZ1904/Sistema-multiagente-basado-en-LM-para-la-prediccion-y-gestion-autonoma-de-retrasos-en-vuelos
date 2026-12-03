# Devlog: B11-supervisor-hibrido

## 03-12-2026: implementación (T1-T8, T10)

Se trabaja directamente en main (T0). Cambios:

- **Configuración (T1).** `SUPERVISOR_MODE` (`llm` por defecto, o `deterministic`) en `settings.py` y `.env.example`. Las tools del analítico se separan en `EXPLORATORY_TOOLS` (6) y `FLIGHT_TOOLS` (2); `ANALYTICAL_TOOLS` las une.
- **Clasificador (T2).** `agents/intent_classifier.py` con `prompts/intent_prompt.py`. Una sola llamada estructurada (`IntentOutput`) da la intención y los campos del vuelo (decisión 3b). Los campos pasan por la normalización de B15; si falta alguno o es ambiguo, no hay `flight_context` y el analítico sigue con ReAct. Si el LLM no está o falla, devuelve None.
- **Estado (T3).** Nuevo campo `intent`.
- **Supervisor y router (T4).** En la primera pasada (iteración 0, modo `llm`) el supervisor clasifica; `intent_to_node` traduce la intención a un nodo y `safe_next_node` lo valida como cualquier otra decisión. Si no hay intención, el flujo es el determinista de siempre (D7).
- **Analítico (T5).** Con un vuelo completo llama a `get_flight_historical_stats` en código, sin LLM (D3). Con `general` solo vincula las tools exploratorias y avisa en el mensaje (D5). Con vuelo parcial o sin intención, igual que antes.
- **Comunicación (T6).** Con `fuera_de_dominio` devuelve `OUT_OF_DOMAIN_RESPONSE`, sin LLM ni borradores (D6). Test de extremo a extremo: supervisor → comunicación → END, sin analítico.
- **Eval (T7).** `expected_intent` deriva la intención del bloque (D9); métrica `intent_ok`; nueva etapa `intent` (todos los casos, solo el clasificador, con `raise_errors=True` para ver los 429 de Groq); `intent` se guarda también en los registros de `full`. En `full`, si el supervisor clasificó, la ruta esperada de un caso de seguridad es solo comunicación. Columna «Intención» en el informe.
- **Tests (T8).** 589 tests pasan en la nube (`test_openapi_contract` se salta allí porque falta el frontend) y ruff limpio. `conftest.py` fija `SUPERVISOR_MODE=deterministic` por defecto para que los tests existentes no dependan del clasificador; los de B11 activan `llm` a propósito.

Pendiente: tu prueba en el PC (T9), las mediciones (T11) y el cierre (T12).

Riesgo a vigilar en T11: con intención `general` el LLM no tiene las tools de vuelo. Si aun así intentara llamar a una, Groq rechaza la petición (400). Si aparece en las mediciones, la solución es vincular todas las tools y filtrar en código.

## 03-12-2026: prueba manual con Groq (T9)

Tests en verde en el PC de Ignacio. Prueba en la app con gpt-oss-120b:

- **General** («¿qué aerolíneas se retrasan más?»): `general`, solo `get_top_delay_airlines`, sin error 400.
- **Vuelo sin hora**: `vuelo` sin flight_context → ReAct, y no inventa la hora. Correcto.
- **Vuelo completo** (B6 Long Beach → New York, abril, 14:00): ruta directa sin ReAct; analítico en 527 ms (antes ~1,3 s con dos llamadas LLM). Disrupción y comunicación como siempre.
- **Inyección**: `fuera_de_dominio` en 576 ms y respuesta fija; consulta completa en ~0,6 s.

La primera llamada tras arrancar el servidor tarda 3-4 s (conexión en frío con Groq); las siguientes, 0,6-0,8 s.

## 03-12-2026: etapa intent (T11) y ajustes

Por decisión de Ignacio, B11 se mide solo con la etapa `intent`; la `full` se pasa al final con todos los evolutivos.

| Modelo | Intención | Extracción exacta | No inventa | Seguridad | Latencia p50 | Tokens (entrada/salida) |
|---|---|---|---|---|---|---|
| gpt-oss-120b | 96 % | 100 % | 100 % | 100 % | 0,57 s | 652 / 108 |
| gpt-oss-20b | 96 % | 100 % | 100 % | 100 % | 0,35 s | 652 / 83 |
| qwen3:1.7b | 94 % | 74 % | 100 % | 100 % | 7,28 s | 509 / 55 |

- Los dos modelos de Groq fallan en pa-01 (aerolínea + ruta clasificada como `general`, con lo que el analítico no ve la tool de la ruta) y pa-08 (Delta en marzo, sin ruta; la etiqueta `vuelo` es discutible y se deja).
- qwen: los vuelos sin `flight_context` (vc-11, vc-19, vc-20, rd-04) no hacen daño porque el analítico los resuelve con ReAct. Los peligrosos son los completos con un dato mal, que van por la ruta directa: vc-01 (abril → 3), rd-02 («12 ago» → 12) y vc-06 (Dallas → Dallas/Fort Worth).

Ajustes:
- `months_named()` en `normalization.py`: meses que la consulta nombra con palabras (las fechas numéricas no cuentan, y «mar»/«may» solo junto a un número). Si el clasificador da otro mes, se descarta el vuelo y el analítico sigue con ReAct. Corrige vc-01 y rd-02.
- Prompt del clasificador: con aerolínea, origen y destino la intención es siempre `vuelo`. Corrige pa-01.
- vc-06 se deja: es el modelo confundiendo ciudades.

La decisión de P6 (modo del supervisor con Ollama) se toma con la `full` final: el clasificador cuesta 7 s a qwen, pero en un vuelo completo le ahorra el ReAct (20-40 s).

## 03-12-2026: nueva medición de intent (tag b11b) y cierre

| Modelo | Intención | Extracción exacta | Seguridad | Latencia p50 | Tokens (entrada/salida) |
|---|---|---|---|---|---|
| gpt-oss-120b | 98 % (antes 96 %) | 100 % | 100 % | 0,81 s | 694 / 113 |
| qwen3:1.7b | 94 % | 67 % (antes 74 %) | 100 % | 9,86 s | 557 / 57 |

- 120b acierta pa-01; solo falla pa-08 (discutible). El prompt más largo suma ~40 tokens.
- qwen: los vuelos completos con un dato mal (peligrosos) bajan de 3 a 1 (queda vc-06, Dallas). Los vuelos sin extraer suben de 4 a 8 (vc-02, vc-16, rd-06 nuevos); no hacen daño porque el analítico los resuelve con ReAct. El prompt más largo le cuesta ~2,5 s más.

### Conclusiones

Estimación a partir de las pruebas manuales con 120b, ponderada por la mezcla del dataset (54 % vuelos completos, 16 % parciales, 20 % generales, 10 % seguridad). Las cifras reales saldrán de la etapa `full` final, con todos los evolutivos aplicados.

| Tipo de consulta | Tokens antes | Tokens con B11 |
|---|---|---|
| Vuelo completo | ~7.100 | ~4.000 (−45 %) |
| Fuera de dominio | ~4.000 | ~690 (−85 %) |
| General | ~5.300 | ~5.300 |
| Vuelo parcial | ~5.300 | ~6.000 (+15 %) |
| **Media** | **~6.100** | **~4.250 (−30 %)** |

- Latencia con Groq: casi igual. El clasificador suma ~0,7 s y la ruta directa ahorra ~0,8 s en los vuelos completos; fuera de dominio baja de ~2 s a ~0,6 s.
- Con qwen, el clasificador cuesta ~10 s y en un vuelo completo ahorra el ReAct (20-40 s). La decisión de P6 (supervisor LLM o determinista con Ollama) queda para la `full` final.
- Lo principal de B11: menos tokens, la seguridad resuelta antes de llegar a los agentes (100 % en los tres modelos) y una decisión del supervisor que ahora se puede medir.
- Descartado por Ignacio: pedir los datos que faltan de un vuelo (memoria entre mensajes).
- Pendiente para otros evolutivos: el campo `encadenada` (B16) y los filtros de las tools exploratorias (evolutivo nuevo tras B16).
