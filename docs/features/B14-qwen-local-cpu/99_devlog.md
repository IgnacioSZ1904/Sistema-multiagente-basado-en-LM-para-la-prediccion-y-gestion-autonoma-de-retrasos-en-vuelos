# Devlog: B14-qwen-local-cpu

## 30-11-2026 · T1–T7 (código, en la nube)

### Cambios
- **`settings.py`:**
  - Timeouts por proveedor: `GROQ_REQUEST_TIMEOUT` (20 s, acepta el antiguo `LLM_REQUEST_TIMEOUT` vía `_groq_timeout_from_env()`) y `OLLAMA_REQUEST_TIMEOUT` (300 s).
  - Nuevos `OLLAMA_NUM_CTX` (4096), `OLLAMA_NUM_THREAD` (0 = núcleos físicos) y `OLLAMA_REASONING` (false).
  - `OLLAMA_KEEP_ALIVE` pasa a 30m, `LLM_MAX_TOKENS` a 1024 y `OLLAMA_MODEL` a `qwen3:4b` (provisional hasta el benchmark).
- **`llm.py`:**
  - `ChatOllama` recibe `num_ctx`, `num_thread` y `reasoning`, y el timeout propio; `ChatGroq` usa `GROQ_REQUEST_TIMEOUT`.
  - Nuevas `physical_cores()` (`psutil` si está; si no, lógicos / 2) y `ollama_num_thread()`.
  - Aviso en el log si el prompt supera el 80 % de `num_ctx`, solo con Ollama. Se hace dentro de `token_usage()`, que ya se llama en cada respuesta de los tres agentes.
  - La comprobación de disponibilidad de Ollama usa un timeout fijo de 5 s.
- **Prompts** (P5a):
  - Comunicación: respuesta final de 120 palabras como máximo y borradores de 60 como máximo.
  - Disrupción: acciones de 20 palabras como máximo y `reasoning` de 60 como máximo.
- **Benchmark:**
  - Nuevo paquete `sgida.evaluation` (lo reutilizará B10) con `llm_benchmark.py`. Ejecuta consultas completas y mide cada llamada con un *callback* de LangChain que lee los tiempos de Ollama de `response_metadata`, atribuyendo cada llamada a su agente.
  - Script `scripts/benchmark_llm.py`, que escribe `docs/benchmark_llm.md`.
- **Documentación:** `.env.example` con el bloque Ollama completo (y sin `LLM_REQUEST_TIMEOUT`). README con `qwen3:4b`, variables del servidor de Ollama y Node 22.12+ (pendiente desde B9).

### Decisiones durante la ejecución
- **Alias sin aviso en el log.** Mantener `LLM_REQUEST_TIMEOUT` funcionando basta: `.env.example` ya usa el nombre nuevo, así que el aviso aportaba poco.
- **Sin `importlib.reload` en los tests.** El alias se lee en una función (`_groq_timeout_from_env`) para poder probarlo. Recargar el módulo `settings` habría creado una segunda clase `Settings` y tests frágiles.
- **Benchmark con consultas completas.** Se usa el grafo real en lugar de llamadas sueltas, porque mide exactamente lo que paga el usuario.
- **`psutil` no se ha añadido.** Sin él, en tu PC 8 lógicos / 2 = 4, que coincide con los núcleos físicos.

### Verificación (nube)
- pytest: **349 passed** (12 nuevos: 8 de la factoría y 4 del benchmark). ruff: OK.

### Pendiente (tu PC)
- T8: `ollama pull` y benchmark.
- T9: elegir el modelo, cambiar `OLLAMA_MODEL` en tu `.env` y hacer una consulta completa con Ollama y otra con Groq.

## 30-11-2026 · T8–T9 (benchmark y elección)

### Resultados (i5-1155G7, 4 hilos, `num_ctx` 4096, sin razonamiento, 1 ejecución)

| Modelo | Carga | Disrupción | General | Generación | Flujo completo |
|---|---|---|---|---|---|
| `qwen3:1.7b` | 4,2 s | 166 s | 43 s | 8–10 tok/s | Sí: 4 tools, `is_disruption`, propuesta y comunicación |
| `qwen3:4b` | 5,4 s | 127 s | 73 s | 5 tok/s | **No**: 0 tools |
| `qwen3:8b` | 14 s | 452 s | 219 s | 2,8 tok/s | Sí, pero demasiado lento |

### Hallazgos
- **`qwen3:4b` no llama a las tools.** Su primera llamada genera exactamente 256 tokens, el tope de `LLM_MAX_TOKENS_TOOLS`, sin ninguna tool. Sin tools no hay predicción, y el supervisor salta a comunicación; por eso parecía «OK» y más rápido. Hipótesis sin verificar: el `qwen3:4b` actual de Ollama razona siempre y `reasoning=False` no lo corta. Se añadieron al benchmark las columnas Tools, Agentes y Disrupción para detectar estos casos.
- **`qwen3:1.7b` repite tools.** Llama dos veces a `get_delay_by_hour` (o tres a `get_top_delay_airports`) con los mismos argumentos hasta agotar los 3 turnos ReAct. El resultado es correcto, pero gasta unos 15 s por turno extra. Mejora candidata: cortar el bucle ReAct si la tool y los argumentos se repiten.
- Con 1.7b, comunicación usa 3.349 de 4.096 tokens de contexto: salta el aviso (> 80 %). De momento no se sube `num_ctx`.

### Decisión de Ignacio
`qwen3:1.7b` como `OLLAMA_MODEL` por defecto. El tiempo es lo que más pesa, y es el único rápido que completa el flujo.

### Cambios
- `settings.py`, `.env.example` y README: `qwen3:1.7b` por defecto. El ejemplo del script de benchmark también.
- pytest: 349 passed. ruff: OK.

## 30-11-2026 · T10 (corte del bucle ReAct por tools repetidas)

Decisión de Ignacio: hacerlo ya en B14.

### Cambios
- **`analytical_agent._run_react_loop`** guarda un diccionario `seen` con cada llamada ya hecha. La clave es la tool más sus argumentos en JSON con claves ordenadas, y el valor es su resultado.
  - Si un turno solo pide llamadas ya hechas, el bucle termina y lo deja en el log.
  - Si un turno mezcla llamadas repetidas y nuevas, las repetidas reciben el resultado guardado: no se ejecutan ni se duplican en `tool_results`. El LLM sigue recibiendo un `ToolMessage` por cada `tool_call`, que es lo que exige el protocolo.
- **Tests:** 4 unitarios nuevos (`tests/unit/test_react_loop_repeated_tools.py`). Además, se ajustó `test_respects_max_react_turns_limit`, que repetía la misma tool y ahora se cortaría en el turno 2. Ahora pide tools distintas.

### Ahorro real (con los logs del benchmark)
- Consulta general (`get_top_delay_airports` ×3): se ahorra el turno 3, unos 8 s.
- Consulta con disrupción: la repetición llegó en el turno 3, que ya era el último, así que no se ahorra ninguna llamada al LLM. Solo se evita la ejecución duplicada.

### Verificación
- pytest: 353 passed. ruff: OK.

## 30-11-2026 · Cierre

- Ignacio probó en su PC una consulta con disrupción usando Ollama (`qwen3:1.7b`) y otra con Groq: las dos funcionan.
- B14 cerrado.
