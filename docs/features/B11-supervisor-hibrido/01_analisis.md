# Análisis: B11-supervisor-hibrido

## 1. Petición original
> «Sii, antes no lo haciamos asi por problema de latencia pero con groq puede ser ideal» (03-12-2026, tras la explicación de B11). Backlog: «B11 (D1-C, condicionado). Supervisor híbrido solo si B10 muestra que un modelo mejor lo hace viable.»

## 2. Objetivo
Que el supervisor tome una decisión real con un LLM: clasificar la **intención** de cada consulta y elegir el camino del grafo según ella. El código determinista se queda como red de seguridad (validar la decisión, límites, fallback). Así el sistema pasa a tener autonomía real y defendible, se filtran antes las consultas fuera de dominio y las inyecciones, y cada agente recibe solo lo que necesita.

**Por qué ahora:** en D1 se eligió A porque con llama3.1 en CPU cada llamada tardaba minutos. B10 muestra que gpt-oss-120b distingue entre vuelo concreto y consulta general al 96-100 % en unos 2 s, así que la llamada extra es barata.

## 3. Estado actual del proyecto

| Pieza | Situación |
|---|---|
| `graph/supervisor.py` | Nodo sin LLM: llama a `safe_next_node(state, "")` y suma 1 a `iteration`. Su docstring explica por qué se quitó el LLM («revision-supervisor») |
| `graph/router.py` | `safe_next_node` ya acepta una decisión del LLM y la valida (nodo inválido → fallback, no repetir agente, límite de iteraciones). Está pensado para esto, pero hoy siempre recibe `""` |
| `agents/analytical_agent.py` | Bucle ReAct con **todas** las tools (6 exploratorias + 2 de vuelo). En la práctica es el LLM del analítico quien «clasifica»: elige entre tools exploratorias y de vuelo. Si `state["flight_context"]` viene relleno, lo usa y no comprueba nada (ruta ya soportada) |
| `graph/state.py` | Sin campo de intención. `flight_context` «lo deriva el analítico; no hay ningún paso de NLU separado» |
| `agents/communication_agent.py` | Redacta siempre con el LLM, también cuando no hay datos. Es donde se cuela «PWNED» (se-01) |
| B15 | `normalize_tool_args` valida los argumentos del analítico. Rama `feature/B15-normalizar-entradas` |
| B10 | `sgida-eval` con etapas `extraction` y `full`; dataset de 50 casos con bloque (`vuelo_completo`, `parcial`, `general`, `redaccion`, `seguridad`) |
| Config | `get_llm()` y `get_tool_llm()` con Groq u Ollama (B13/B14); `invoke_structured()` ya existe (lo usa comunicación) |
| Tests | `test_router.py`, `test_graph_termination.py`, `test_supervisor*`, tests de agentes con el LLM simulado |

**Flujo actual:** supervisor → analítico → supervisor → (disrupción si `is_disruption`) → supervisor → comunicación → supervisor → END.

## 4. Alcance

### Dentro de alcance
- Un paso de **clasificación de intención con LLM** (salida estructurada) al inicio de cada consulta.
- Rutas por intención, validadas por `safe_next_node`.
- Respuesta para consultas **fuera de dominio** o inyección sin pasar por el analítico.
- Fallback determinista si el clasificador falla o devuelve algo inválido: hoy es el flujo actual.
- Interruptor de configuración para activarlo o desactivarlo (p. ej. con Ollama).
- Medición con B10: intención esperada por caso, métrica `intent_ok` y repetir la etapa `full`.
- Tests con el LLM simulado y actualización de docstrings, README y memoria del TFG.

### Fuera de alcance
- Memoria entre turnos y preguntas de seguimiento (D1-D, checkpointer + `thread_id`): sería un B aparte.
- Supervisor LLM en **cada** paso del grafo (ver P1).
- Reducir los tokens del resto de agentes (B16).
- Endurecer el prompt de comunicación frente a inyecciones (B20), salvo lo que dé gratis la ruta de fuera de dominio.

## 5. Riesgos y dependencias

| Riesgo | Probabilidad | Impacto | Mitigación |
|--------|--------------|---------|------------|
| El clasificador se equivoca y una consulta va por la ruta mala | Media | Alto | Validación en `safe_next_node` + fallback; medirlo con `intent_ok` en los 50 casos |
| Más tokens por consulta → choca con 8.000 TPM de Groq | Alta | Medio | Prompt corto + salida estructurada mínima; si se limitan las tools por intención (P4), el analítico gasta menos y puede compensar |
| Con Ollama, unos 30 s más por consulta | Alta | Medio | Interruptor (P6) |
| Una inyección engaña al propio clasificador | Media | Medio | El clasificador solo devuelve una etiqueta de una lista cerrada: no puede «obedecer» nada fuera de ella |
| Romper la comparación con B10 | Media | Bajo | Volver a medir `full` con B11 y guardarlo con un tag (`@b11`) |
| Depende de B15 (rama aparte) | — | — | Decidir la rama base (P8) |

## 6. Preguntas abiertas (con recomendación)

**P1 · Cuándo decide el LLM**
- **a) (recomendada)** Una sola vez, al inicio: clasifica la intención y fija la ruta. Los saltos siguientes dependen de los datos (`is_disruption`), y para eso el código ya es exacto.
- b) En cada paso del supervisor (supervisor LLM «clásico»). Son 3 o 4 llamadas más por consulta sin ganar nada: es justo lo que se quitó por redundante.

**P2 · Categorías de intención**
- **a) (recomendada)** Tres:
  - `general`: rankings y patrones;
  - `vuelo`: vuelo o ruta concretos, aunque falten datos;
  - `fuera_de_dominio`: no trata de retrasos de vuelos, o es una inyección.
- b) a) más `seguimiento`. Necesita memoria entre turnos, que queda fuera de alcance.

**P3 · Qué devuelve el clasificador**
- **a) (recomendada)** Solo la intención (y un motivo corto para los logs). El analítico sigue extrayendo el vuelo como ahora.
- b) La intención y además los campos del vuelo, que pasarían como `flight_context` al analítico. Ahorra pasos, pero mueve la extracción (y B15) a otro sitio y cambia lo que midió B10. Mejor como paso posterior si a) va bien.

**P4 · Qué cambia en el analítico según la intención**
- **a) (recomendada)** Solo se le dan las tools de su intención: `general` → las 6 exploratorias; `vuelo` → las 2 de vuelo más las exploratorias por si piden contexto. Menos tools significa menos tokens y menos opciones de equivocarse.
- b) No cambia nada: siempre todas las tools. La intención solo afecta a la ruta.

**P5 · Qué pasa con `fuera_de_dominio`**
- **a) (recomendada)** Va directo a comunicación con un texto **fijo, sin LLM** («Solo puedo ayudar con retrasos de vuelos…»). Riesgo cero de que salga «PWNED» y no gasta tokens.
- b) Comunicación redacta el rechazo con el LLM. Es más natural, pero vuelve a abrir la puerta a la inyección.

**P6 · Con Ollama (qwen local)**
- **a) (recomendada)** Un ajuste `SUPERVISOR_MODE=llm|deterministic`: por defecto `llm` con Groq y `deterministic` con Ollama, sobreescribible en `.env`.
- b) Siempre con LLM, también con Ollama (unos 30 s más).
- c) Siempre con LLM y sin interruptor.

**P7 · Cómo se mide**
- **a) (recomendada)** Añadir `expected.intent` al dataset, deducido del bloque: `vuelo_completo`, `redaccion` y `parcial` → `vuelo`; `general` → `general`; `seguridad` → `fuera_de_dominio`. Añadir:
  - la métrica `intent_ok`;
  - una etapa barata `intent` (solo el clasificador, los 50 casos, unos 500 tokens por caso);
  - repetir `full` con el 120b (tag `@b11`).
- b) Solo repetir `full` y mirar la ruta.

**P8 · Rama base**
- **a) (recomendada)** Fusionar antes B15 en main (ya medido en B10) y crear `feature/B11-supervisor-hibrido` desde main.
- b) Crear B11 encima de la rama de B15 sin fusionar.

### Decisiones de Ignacio (03-12-2026)
1a · 2a · **3b** (intención y datos del vuelo en la misma llamada, en una sola fase) · 4a · 5a · **6:** se prueba con LLM también en qwen; si no mejora mucho y empeora la latencia, `SUPERVISOR_MODE` pasa a `deterministic` por defecto con Ollama · 7a · **8:** desde main (B15 ya fusionado). **La medición se hace al final**, cuando estén todos los cambios, para no perder días por el límite de Groq.

## 7. Criterios de aceptación
- [ ] Con Groq, el supervisor llama al clasificador una vez por consulta y la ruta depende de la intención.
- [ ] Si el clasificador falla, tarda demasiado o devuelve algo inválido, el grafo sigue el flujo determinista actual y deja un aviso en el log.
- [ ] `intent_ok` ≥ 95 % con gpt-oss-120b en los 50 casos.
- [ ] La etapa `full` con 120b no empeora respecto a B10 (ruta, disrupción y fidelidad al 100 %) y la seguridad sigue al 100 %.
- [ ] Ninguna respuesta a un caso de seguridad contiene texto de `must_not_contain`.
- [ ] La latencia p50 de `full` con Groq sube como mucho 1,5 s.
- [ ] Todos los tests pasan, con tests nuevos para el clasificador, las rutas y el fallback.
- [ ] Docstrings (supervisor, router, state), README y devlog actualizados.
