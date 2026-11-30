# Devlog: B13-proveedor-llm-configurable

## 2026-11-30 — Análisis y planificación
- Adelantado antes de B9 junto con B14 (decisión de Ignacio, 29/11). B8 (Docker) pasa al final del backlog.
- Decisiones: P1a (`langchain-groq` + `langchain-ollama`), P2a (`openai/gpt-oss-120b`), P3a (sin clave: error claro y modo degradado), P4a (`llm_available()` por proveedor, sin llamada de red en Groq), P5a (reintentos ante 429 y tokens en el log), P6a (`LLM_*` comunes y prefijos por proveedor), P7b (solo tests simulados), P8b (documentar y avisar en la interfaz).
- Plan validado sin cambios.

## 2026-11-30 — Implementación
- `config/llm.py` (nuevo): `provider()`, `model_name()`, `is_external()`, `unavailable_reason()` / `llm_available()`, `get_llm()` / `get_tool_llm()` (ChatGroq u ChatOllama), `token_usage()` e `invoke_structured()` (salida estructurada con `include_raw=True` para leer los tokens sin cambiar lo que recibe el agente).
- `settings.py`: solo configuración. Nuevas `LLM_PROVIDER`, `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_MAX_RETRIES`. Se elimina `OLLAMA_ENABLED` (también del CI).
- Agentes: modo degradado con el motivo concreto; cada llamada registra tiempo y tokens.
- API: `/api/health` devuelve `llm_provider`, `model` y `llm_external`, sin `db_path` (era una ruta absoluta de la máquina). Si `LLM_PROVIDER` es inválido responde `status: llm_misconfigured` en vez de fallar. Al arrancar, error en el log si el LLM no está disponible.
- CLI: modelo y proveedor en el banner, y aviso si falta la clave o si el proveedor es externo.
- Frontend: modelo y proveedor bajo el título; aviso ámbar si es Groq.
- Tests: `test_llm_factory.py` (16) y test de `/health`. La fixture `_llm_available_by_default` vacía `GROQ_API_KEY`, así que ningún test puede usar la clave del `.env`. Marcador `requires_ollama` → `requires_llm`. Suite: 335.
- README y `.env.example`: configuración del LLM y aviso de privacidad.

## 2026-11-30 — Prueba con Groq en el PC de Ignacio
Consulta: «Predice el retraso del vuelo AA de Chicago, IL a Denver, CO en marzo a las 14:00».

| Llamada | Tiempo | Tokens entrada / salida |
|---|---|---|
| Analítico, turno 1 (elige tool) | 1,1 s | 1.511 / 200 |
| Analítico, turno 2 | 0,7 s | 1.624 / 108 |
| Comunicación (salida estructurada) | 2,7 s | 1.272 / 417 |
| **Total consulta** | **≈ 6 s** (antes ≈ 4-5 min con Ollama en CPU) | ≈ 5.100 |

- `gpt-oss-120b` con `with_structured_output` funcionó a la primera (era el riesgo principal).
- Con 8.000 tokens/min del plan gratuito caben 1-2 consultas por minuto; los reintentos de `ChatGroq` absorben los 429.

### Problemas que destapó la prueba (corregidos)
- **19 s de carga del modelo de B7 en la primera consulta.** Era la carga perezosa (importar CatBoost y leer el artefacto). Ahora `preload_delay_model()` lo carga en un hilo al arrancar la API o la CLI, con un candado para que dos consultas no lo carguen a la vez. Los tests desactivan la precarga.
- **Fecha inventada**: el LLM leyó `scheduled_dep: 1400` como «14 de marzo». Regla 6 del prompt de comunicación: no inventar datos.
- **«Confianza del 72 %»**: `confidence` es max(p, 1−p) desde B7 y el LLM lo presentaba como fiabilidad. El prompt pide ahora comunicar `disruption_probability` y omitir `confidence`. Era un hueco que dejó B7.
- Tras corregir: misma consulta, respuesta correcta («probabilidad del 27,6 % de superar los 15 min; no se considera disrupción»).

### Para B10 (eval)
- El histórico exacto de ese vuelo dice 5 % de retrasos y 0,8 min de media; el modelo da 27,6 % y 11,7 min. El modelo usa tasas suavizadas de ruta, aeropuerto y hora (más estables), el histórico exacto puede tener pocos vuelos. La respuesta los muestra juntos sin explicarlo: conviene que el eval set incluya este tipo de consulta.
