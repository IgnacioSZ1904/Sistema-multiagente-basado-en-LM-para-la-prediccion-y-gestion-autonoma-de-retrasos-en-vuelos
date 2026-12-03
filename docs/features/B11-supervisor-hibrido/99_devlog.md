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
