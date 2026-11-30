# Tareas pendientes: B14-qwen-local-cpu

- [x] T1. `settings.py`: timeouts por proveedor (con alias de `LLM_REQUEST_TIMEOUT`), `OLLAMA_NUM_CTX`, `OLLAMA_NUM_THREAD`, `OLLAMA_REASONING`, `keep_alive` de 30m y `LLM_MAX_TOKENS` de 1024.
- [x] T2. `llm.py`: parámetros nuevos en `ChatOllama`, timeout propio en `ChatGroq`, `physical_cores()` y aviso de contexto.
- [x] T3. Tests de la factoría (parámetros, timeouts, alias, núcleos, aviso).
- [x] T4. Prompts de disrupción y comunicación con límites de longitud; tests de formato en verde.
- [x] T5. `scripts/benchmark_llm.py`, con un test del cálculo de métricas a partir de una respuesta simulada.
- [x] T6. `.env.example` y README (bloque Ollama y variables del servidor).
- [x] T7. Verificación en la nube: pytest y ruff. Copiar a tu PC.
- [x] T8. **Tú:** `ollama pull` y benchmark. Pegas la tabla.
- [x] T9a. Fijar `OLLAMA_MODEL` por defecto con el ganador (`qwen3:1.7b`).
- [x] T10. Cortar el bucle ReAct si el LLM solo repite tools ya ejecutadas (tests).
- [x] T9b. **Tú:** prueba de una consulta completa (Ollama y Groq) y `99_devlog.md`.
