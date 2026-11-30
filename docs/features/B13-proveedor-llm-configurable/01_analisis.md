# Análisis: B13-proveedor-llm-configurable

## 1. Petición original
> B13 (D2) del backlog: "Proveedor LLM configurable (LLM_PROVIDER, URL base y clave en .env) con Groq por defecto y Ollama como alternativa."
> Adelantado antes de B9 (decisión de Ignacio, 29/11), junto con B14 (Qwen local optimizado).

## 2. Objetivo
Que SGIDA responda en **segundos** en lugar de los 4-5 minutos actuales, usando Groq (LLM en la nube, gratuito con límites) por defecto, sin perder la opción de funcionar **100 % en local** con Ollama cambiando una variable del `.env`.

## 3. Estado actual

### 3.1 Dónde se usa el LLM
| Agente | Llamada | Cuántas por consulta |
|---|---|---|
| `analytical_agent` | `get_tool_llm().bind_tools(ANALYTICAL_TOOLS)`: bucle ReAct (el LLM elige qué tools llamar) | hasta 3 turnos (`_MAX_REACT_TURNS`), con 1 reintento cada uno |
| `disruption_agent` | `get_llm().with_structured_output(DisruptionNarrative)` | 1 (solo si hay disrupción) |
| `communication_agent` | `get_llm().with_structured_output(CommunicationOutput)` | 1 |

En total, de 2 a 5 llamadas por consulta. Con Ollama en tu CPU, cada una tarda entre 40 y 100 s.

### 3.2 Cómo está atado a Ollama
- `config/settings.py`: `get_llm()` y `get_tool_llm()` crean siempre `ChatOllama` con parámetros propios de Ollama (`num_predict`, `keep_alive`, `base_url`).
- `Settings.ollama_available()` hace un GET a `/api/tags` de Ollama. La usan los tres agentes para entrar en **modo degradado** (respuesta mínima sin LLM) si no hay modelo. Los mensajes al usuario dicen «Ollama no disponible».
- `.env.example`: solo variables `OLLAMA_*`.
- Tests: 111 referencias a `ollama_available`, `get_llm` y `get_tool_llm` en `conftest.py` y los tests de integración (siempre simulados; ningún test llama a un LLM real).

### 3.3 Groq (comprobado el 29/11/2026 en su documentación)
- API **compatible con la de OpenAI** en `https://api.groq.com/openai/v1`, con clave (`GROQ_API_KEY`) que se crea gratis en console.groq.com.
- Corre los modelos en hardware propio (LPU): cientos de tokens por segundo. Una llamada que hoy tarda 60 s tarda 1-2 s.
- Admite *tool calling* y salida estructurada, que es lo que usan nuestros agentes.
- **Límites** de los modelos `openai/gpt-oss-20b` y `openai/gpt-oss-120b`: 30 peticiones/min, 1.000/día, **8.000 tokens/min** y 200.000 tokens/día. El de tokens por minuto es el que más aprieta: una consulta con resultados de tools grandes puede gastar varios miles. Hay que medirlo y tratar el error 429 (límite superado) con reintento.
- El catálogo de modelos cambia a menudo. El nombre del modelo debe ir en `.env`, nunca en el código.

### 3.4 Conceptos
- **Proveedor**: quién ejecuta el modelo (Ollama en tu PC, Groq en la nube). LangChain da a todos la misma interfaz (`invoke`, `bind_tools`, `with_structured_output`), así que los agentes no tienen que saber cuál es.
- **Factoría**: una función (`get_llm()`) que decide qué clase crear según la configuración. Los agentes la llaman sin cambios.
- **API compatible con OpenAI**: muchos proveedores (Groq, OpenRouter, LM Studio, el propio Ollama en `/v1`) aceptan el mismo formato de petición que OpenAI. Un cliente «OpenAI» con otra URL base sirve para todos.
- **429 / rate limit**: respuesta del servidor cuando se superan los límites. Se resuelve esperando lo que indique la cabecera `retry-after` y reintentando.

## 4. Preguntas para ti

**P1. ¿Con qué librería hablamos con Groq?**
- a) `langchain-groq` (`ChatGroq`), el integrador oficial: conoce las particularidades de Groq (tool calling, salida estructurada, errores). Ollama sigue con `langchain-ollama`. Dos proveedores explícitos. *(recomendada)*
- b) `langchain-openai` (`ChatOpenAI` con `base_url`): un proveedor genérico «compatible con OpenAI» que sirve para Groq, OpenRouter, LM Studio… Más flexible, pero la salida estructurada depende de lo que soporte cada modelo y falla de formas menos claras.
- c) Ambas: `groq`, `ollama` y `openai_compatible`. Más código y tests para una flexibilidad que hoy no se usa.

**P2. ¿Qué modelo de Groq por defecto?**
- a) `openai/gpt-oss-120b`: el más capaz de los que tienen límites documentados; mejor en elegir tools y seguir esquemas. *(recomendada)*
- b) `openai/gpt-oss-20b`: más rápido y ligero, con los mismos límites; puede fallar más en el bucle de tools.
- c) Decidirlo con datos en B10 (eval set). Mientras, a). *(compatible con a)*

**P3. Si eliges Groq y falta la clave:**
- a) Error claro al arrancar la API o la CLI («falta `GROQ_API_KEY`; créala en console.groq.com o usa `LLM_PROVIDER=ollama`») y modo degradado en las consultas. *(recomendada)*
- b) Pasar automáticamente a Ollama. Más cómodo, pero esconde la configuración: crees que usas Groq y estás en local (o al revés).

**P4. ¿Cómo comprobamos que el LLM está disponible?** (hoy, un GET a Ollama antes de cada agente)
- a) `llm_available()` según el proveedor: en Groq, que haya clave (sin llamada de red); en Ollama, el GET actual. Los errores reales (red, 429) los gestiona cada llamada con sus reintentos. Los mensajes dicen «LLM no disponible» con el proveedor. *(recomendada)*
- b) En Groq, también una llamada a `/models` cacheada 60 s. Detecta claves inválidas antes, pero gasta peticiones del límite.

**P5. ¿Qué hacemos con los límites de Groq (8.000 tokens/min)?**
- a) Reintento con espera en los 429 (`max_retries` del cliente, respetando `retry-after`), registrar los tokens de cada llamada en el log y medir cuántos gasta una consulta típica. Si se acerca al límite, recortar los resultados de las tools que se envían al LLM. *(recomendada)*
- b) Solo reintentos, sin medir.

**P6. ¿Parámetros por proveedor?**
- a) Comunes en `LLM_*` (temperatura, máximo de tokens, timeout) y propios con prefijo (`OLLAMA_KEEP_ALIVE`, `GROQ_API_KEY`, `GROQ_MODEL`, `OLLAMA_MODEL`). Cambiar de proveedor = cambiar `LLM_PROVIDER`. *(recomendada)*
- b) Un único `LLM_MODEL` y `LLM_BASE_URL` para cualquier proveedor. Menos variables, pero al cambiar de proveedor hay que tocar varias a la vez.

**P7. ¿Tests contra el LLM real?**
- a) Todo sigue simulado. Se añaden tests de la factoría (clase correcta por proveedor, error sin clave) y una **prueba opcional** marcada `@pytest.mark.llm` que hace una consulta real con Groq solo si hay `GROQ_API_KEY` (la CI no la ejecuta). *(recomendada)*
- b) Solo simulados.

**P8. Privacidad: con Groq, la pregunta del usuario y los resultados de las tools salen a un servicio externo (EE. UU.).** Los datos son públicos (BTS) y las notificaciones son simuladas, así que hoy no hay datos personales reales.
- a) Documentarlo en el README y en `.env.example`, recordando `LLM_PROVIDER=ollama` para uso 100 % local. *(recomendada)*
- b) Además, un aviso visible en la interfaz cuando el proveedor es externo.

## 5. Decisiones (30/11/2026)
P1a, P2a, P3a, P4a, P5a, P6a, **P7b** (solo tests simulados), **P8b** (documentarlo y aviso visible en la interfaz cuando el proveedor es externo).

## 6. Relación con B14
B14 (Qwen local optimizado para CPU) toca solo el proveedor `ollama`: modelo, `num_ctx`, hilos y `keep_alive`. Con la factoría de B13 hecha, B14 es configuración y medición. Se analizará al cerrar B13.
