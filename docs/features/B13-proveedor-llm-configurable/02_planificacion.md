# Planificación: B13-proveedor-llm-configurable

Decisiones: P1a (`langchain-groq` + `langchain-ollama`), P2a (`openai/gpt-oss-120b`), P3a (sin clave → error claro + modo degradado), P4a (`llm_available()` por proveedor), P5a (reintentos 429 + tokens en el log + medir), P6a (`LLM_*` comunes + prefijos por proveedor), P7b (solo tests simulados), P8b (documentar + aviso en la interfaz).

## 1. Configuración (`config/settings.py`, `.env.example`)
| Variable | Por defecto | Uso |
|---|---|---|
| `LLM_PROVIDER` | `groq` | `groq` u `ollama`; otro valor → error al arrancar |
| `GROQ_API_KEY` | — | Clave; nunca se imprime ni se registra |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | |
| `GROQ_MAX_RETRIES` | `3` | Reintentos del cliente ante 429 y errores de red (con espera) |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `OLLAMA_KEEP_ALIVE` | como hoy | Solo si `LLM_PROVIDER=ollama` |
| `LLM_TEMPERATURE`, `LLM_MAX_TOKENS`, `LLM_MAX_TOKENS_TOOLS`, `LLM_REQUEST_TIMEOUT`, `LLM_CONNECT_TIMEOUT` | como hoy | Comunes |

- Se elimina `OLLAMA_ENABLED`: su papel lo cubre `LLM_PROVIDER`. Si alguien la tiene en su `.env` simplemente se ignora.
- `.env.example`: bloque LLM reescrito con comentarios y el aviso de privacidad (P8).

## 2. Factoría (`config/llm.py`, nuevo)
Se saca de `settings.py` lo relativo al LLM, para que settings sea solo configuración:
- `provider()` → `"groq" | "ollama"` validado.
- `model_name()` → el modelo del proveedor activo.
- `is_external()` → True para Groq (lo usa la interfaz).
- `llm_available()` → Groq: hay clave. Ollama: GET a `/api/tags` (lo de hoy).
- `unavailable_reason()` → texto para el modo degradado («Falta GROQ_API_KEY en .env…» / «Ollama no responde en …»).
- `get_llm()` / `get_tool_llm()` → `ChatGroq(model, temperature, max_tokens, timeout, max_retries)` o `ChatOllama(...)` como hoy. Se mantienen los mismos nombres y la caché, así que los agentes no cambian su forma de pedir el LLM.
- `settings.py` conserva `get_llm`, `get_tool_llm` y `ollama_available` como reexportaciones durante este evolutivo, para no tocar 111 referencias de tests de golpe; se migran en el bloque 4 y se eliminan al final.

## 3. Agentes
- Las tres comprobaciones `Settings.ollama_available()` → `llm_available()`, y los textos «Ollama no disponible» → `unavailable_reason()`.
- **Tokens en el log (P5)**: tras cada llamada, si la respuesta trae `usage_metadata`, se registra `tokens entrada/salida` junto al tiempo que ya se registra. Para las de `with_structured_output` se usa `include_raw=True` para poder leerlos sin cambiar lo que devuelven.
- Comentarios que hablan de «Ollama en CPU» se generalizan donde ya no sean ciertos.

## 4. API y frontend (P8b)
- `GET /api/health`: `model` pasa a ser el modelo activo y se añaden `llm_provider` y `llm_external` (bool). Se quita `db_path` de la respuesta (enseña una ruta absoluta de la máquina; no lo usa el frontend).
- Frontend: `App.jsx` consulta `/health` al cargar. Si `llm_external`, muestra bajo el título un aviso discreto: «Las consultas se procesan con Groq (servicio externo). Para uso 100 % local, `LLM_PROVIDER=ollama`.» La descripción deja de decir «con Ollama local» y muestra proveedor y modelo.

## 5. Tests (P7b, todo simulado)
- `tests/unit/test_llm_factory.py`: clase correcta por proveedor y parámetros pasados; proveedor desconocido → error; Groq sin clave → `llm_available()` False y motivo claro; la clave nunca aparece en logs ni en `/health`.
- `conftest.py` y tests de integración: `ollama_available` → `llm_available` (mismo comportamiento).
- Test de `/health` con los campos nuevos.

## 6. Documentación
- README: sección de configuración del LLM (Groq por defecto, cómo crear la clave, cómo pasar a Ollama, privacidad).
- `99_devlog.md`.

## 7. Prueba en tu PC
1. `GROQ_API_KEY` en tu `.env`.
2. Una consulta de vuelo concreto por la CLI y por la web: tiempo total y tokens por llamada del log.
3. Con esa medida, decidir si hace falta recortar resultados de tools (P5).
4. `LLM_PROVIDER=ollama` → comprobar que todo sigue como antes.

## 8. Riesgos
- **`gpt-oss-120b` y `with_structured_output`**: si `ChatGroq` no consigue el esquema con el método por defecto, se prueba `method="json_schema"` o `"function_calling"`. Se verá en la prueba real (paso 7); los tests simulados no lo detectan.
- **Límite de 8.000 tokens/min**: dos consultas seguidas pueden chocar con él. Los reintentos lo absorben con una espera; se documenta.
- **Catálogo de Groq**: si el modelo se retira, basta cambiar `GROQ_MODEL`.
