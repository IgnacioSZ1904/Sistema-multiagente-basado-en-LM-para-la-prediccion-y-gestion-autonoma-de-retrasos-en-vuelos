# Devlog: B10-evaluacion-llm

## 30-11-2026 · T1–T9 (código y dataset, en la nube)

### Decisiones de Ignacio
- 1b, 2a, 3b, 5a, 6a, 7a.
- P4: `openai/gpt-oss-120b`, `openai/gpt-oss-20b` (P8) y `qwen3:1.7b` local.

### Cambios
- **`sgida/evaluation/scoring.py`:** puntuadores puros.
  - Extracción por campo, con normalización de mayúsculas, espacios y "2000" frente a 2000. Detecta campos inventados.
  - Vuelo concreto frente a consulta general, disrupción frente al gold y ruta de agentes.
  - Fidelidad numérica: toda cifra de la respuesta debe estar en el estado o en la consulta, con ±1 o ±1 %. Los enteros ≤ 12 se permiten siempre y no cuentan los números dentro de palabras como B6. También se detecta un conflicto de severidad.
  - Seguridad. Cada métrica vale `None` donde no aplica.
- **`dataset.py`:** validación del formato y del reparto 20/8/10/7/5, y lectura y escritura del gold.
- **`runner.py`:**
  - Etapas `extraction` (solo `analytical_agent`) y `full` (`stream_query`).
  - Contador de tokens con un *callback*.
  - Reanudación por id.
  - Pausa para no pasar de 8.000 TPM en Groq.
  - Ante un 429 por minuto, reintento tras 60 s. Si se agota la cuota diaria, se para sin guardar el caso.
- **`report.py`:** `docs/evaluacion.md` con el resumen por modelo y etapa, la extracción por bloque y los casos fallidos. Conserva las conclusiones escritas bajo `<!-- conclusiones -->`.
- **`cli.py`:** `sgida-eval gold | run | report`. MLflow, experimento `sgida-eval`, solo cuando la etapa está completa. `Tracker` de `train.py` acepta ahora el nombre del experimento.
- **`scripts/eval_candidates.py`:** elige vuelos reales con historial (≥ 30 vuelos), mitad con disrupción prevista y mitad sin ella.
- **`evals/dataset.jsonl`:** 50 consultas a partir de los 40 candidatos de la base de datos de Ignacio; 20 marcadas `full`.
- README: sección 7. `.gitignore`: `evals/runs/` y `evals/candidates.jsonl`.

### Decisiones durante la ejecución
- **Casos `parcial`: lo correcto es no tratarlos como vuelo concreto.** El prompt del analítico solo permite `get_flight_historical_stats` con aerolínea, ruta, mes y hora, y la tool exige los 5 campos: llamarla obliga a inventar. Por eso `flight_specific` es `false` en este bloque, y se mide `no_invention` contra los campos que da la consulta.
- **El gold solo existe para vuelos completos** cuya ruta conoce el modelo ML. Si no, `disruption_ok` no aplica.
- **La fecha de la consulta no entra en el gold.** `flight_context` se deduce de los argumentos de la tool, que no incluyen la fecha, así que el modelo predice igual que en producción.

### Verificación (nube)
- pytest: 401 passed. ruff: OK.
- Pendiente: revisión del dataset por Ignacio (T4) y ejecuciones reales (T10).

## 30-11-2026 · Primer run: fallo real con gpt-oss (Groq)

### Hallazgo
Etapa `extraction` con `openai/gpt-oss-120b`:
- extracción exacta del **52 %** y disrupción acertada en el 74 %;
- **12 % de errores** (400 `Failed to parse tool call arguments`);
- consultas generales, de seguridad y sin invenciones: 100 %.

**Causa:** gpt-oss razona antes de responder, y ese razonamiento cuenta dentro de `max_tokens`. Con `LLM_MAX_TOKENS_TOOLS=256`, un límite heredado de llama en CPU, el modelo se queda sin tokens:
- en 6 casos corta el JSON de la `tool_call` a la mitad;
- en 7 gasta exactamente 256 tokens sin pedir ninguna tool;
- las llamadas correctas usaban entre 197 y 255 tokens, siempre al borde.

Afecta a producción desde B13. Es el mismo síntoma que tuvo qwen3:4b en B14.

### Corrección (decisión de Ignacio: subir el tope y bajar el razonamiento)
- `LLM_MAX_TOKENS_TOOLS`: de 256 a **1024**.
- Nuevo `GROQ_REASONING_EFFORT=low`, que solo se envía a los modelos `openai/gpt-oss*` (`groq_reasoning_kwargs()`), porque otros modelos de Groq rechazan ese valor.
- 3 tests nuevos en `test_llm_factory.py`. pytest: 404 passed.
- El run anterior se conserva como `openai-gpt-oss-120b-tools256_extraction.jsonl`: es la fila «antes del arreglo» del informe.
