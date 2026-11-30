# Benchmark de modelos locales (Ollama)

Generado el 2026-11-30 12:06 con `scripts/benchmark_llm.py`.

- CPU: Intel64 Family 6 Model 140 Stepping 2, GenuineIntel · hilos usados: 4
- `OLLAMA_NUM_CTX=4096` · `OLLAMA_REASONING=False` · `LLM_MAX_TOKENS=1024`
- Carga inicial (s): qwen3:1.7b 4.2, qwen3:4b 5.4, qwen3:8b 14.0

| Modelo | Consulta | OK | Tiempo total (s) | Llamadas LLM | Tokens prompt | Tokens salida | Lectura (tok/s) | Generación (tok/s) | Agente más lento | Nota |
|---|---|---|---|---|---|---|---|---|---|---|
| qwen3:1.7b | disrupcion | ✅ | 165.8 | 5 | 11967 | 571 | 160.4 | 8.1 | disruption_agent |  |
| qwen3:1.7b | general | ✅ | 43.0 | 4 | 8137 | 184 | 531.7 | 10.0 | analytical_agent |  |
| qwen3:4b | disrupcion | ✅ | 127.3 | 2 | 2770 | 334 | 52.9 | 5.1 | analytical_agent |  |
| qwen3:4b | general | ✅ | 73.1 | 2 | 2698 | 327 | 909.8 | 5.4 | analytical_agent |  |
| qwen3:8b | disrupcion | ✅ | 452.0 | 5 | 10085 | 495 | 38.2 | 2.8 | communication_agent |  |
| qwen3:8b | general | ✅ | 219.2 | 4 | 8405 | 371 | 104.7 | 2.9 | communication_agent |  |

Lectura = velocidad leyendo el prompt; generación = velocidad escribiendo la respuesta.
