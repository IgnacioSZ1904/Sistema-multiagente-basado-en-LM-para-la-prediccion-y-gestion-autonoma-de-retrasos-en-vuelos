# Planificación: B14-qwen-local-cpu

## 1. Enfoque técnico

B14 tiene tres partes:

1. Ajustar `ChatOllama` en la factoría de B13 (timeout propio, `num_ctx`, `num_thread`, `reasoning`, `keep_alive`).
2. Acortar la salida de los agentes que redactan, que en CPU es lo que más tarda.
3. Un script de benchmark que lanzas tú para elegir el modelo con datos.

Groq sigue siendo el proveedor por defecto; ningún cambio debe empeorarlo.

## 2. Decisiones de diseño

| Decisión | Alternativas | Justificación |
|---|---|---|
| `GROQ_REQUEST_TIMEOUT=20` y `OLLAMA_REQUEST_TIMEOUT=300` (P3a); `LLM_REQUEST_TIMEOUT` se mantiene como alias de compatibilidad para Groq, con aviso en el log | Timeout único | Groq detecta cuelgues rápido y Ollama no se corta. El alias evita romper tu `.env` actual |
| `OLLAMA_NUM_THREAD` por defecto = núcleos físicos (4 en tu PC), detectados con `psutil` si está instalado y, si no, con `os.cpu_count() // 2` | Fijo en el código | Funciona en cualquier máquina; tu PC tiene 4 físicos y 8 lógicos |
| `OLLAMA_NUM_CTX=4096` y aviso si el prompt supera el 80 % | 8192 | El prompt más largo ronda 2.500 tokens; un contexto mayor gasta RAM y tiempo |
| `OLLAMA_REASONING=false` (P2a), que se pasa como `reasoning` | Siempre activo | En CPU el razonamiento multiplica la generación |
| `OLLAMA_KEEP_ALIVE=30m` | 5m | Evita recargar el modelo (10–30 s) entre consultas espaciadas |
| **Salida más corta por instrucciones del prompt**: respuesta final de 120 palabras como máximo y cada borrador de 60 como máximo (P5a) | Recortar solo con `max_tokens` | Cortar la generación a la fuerza deja el JSON de la salida estructurada a medias y falla el parseo. `max_tokens` queda solo como red de seguridad |
| `LLM_MAX_TOKENS` baja de 2048 a 1024 como red de seguridad | Dejarlo igual | La salida medida máxima es de unos 890 tokens; 1024 la cubre y limita el peor caso en CPU |
| Benchmark con llamadas **reales del sistema**: un turno ReAct del analítico y la salida estructurada de disrupción y comunicación, con un estado de ejemplo fijo | Un prompt genérico tipo «hola» | Mide lo que de verdad pagas en una consulta |
| Métricas del benchmark sacadas de la respuesta de Ollama (`prompt_eval_count/duration`, `eval_count/duration`, `load_duration`) | Cronometrar desde fuera | Separa la lectura del prompt, la generación y la carga |
| `psutil` como dependencia opcional del grupo `dev` | Dependencia principal | Solo sirve para detectar núcleos; el sistema funciona sin él |

## 3. Cambios por módulo

- `config/settings.py`:
  - nuevos `GROQ_REQUEST_TIMEOUT`, `OLLAMA_REQUEST_TIMEOUT`, `OLLAMA_NUM_CTX`, `OLLAMA_NUM_THREAD`, `OLLAMA_REASONING`;
  - `OLLAMA_KEEP_ALIVE` por defecto pasa a `30m`;
  - `OLLAMA_MODEL` por defecto: el que gane el benchmark (provisionalmente `qwen3:4b`);
  - `LLM_MAX_TOKENS` pasa a 1024.
- `config/llm.py`:
  - `_build()` pasa los parámetros nuevos a `ChatOllama` y el timeout propio a `ChatGroq`;
  - `physical_cores()`;
  - `invoke_structured()` y el analítico avisan en el log si `prompt_tokens > 0,8 × num_ctx`, solo con Ollama.
- `prompts/communication_prompt.py` y `prompts/disruption_prompt.py`: límites de longitud explícitos.
- `scripts/benchmark_llm.py` (nuevo):
  - `--models qwen3:1.7b,qwen3:4b,qwen3:8b --runs 3`;
  - calentamiento, las 3 llamadas tipo, validez de la salida y tabla Markdown en `docs/benchmark_llm.md`.
- `.env.example` y `README.md`:
  - bloque Ollama;
  - `ollama pull`;
  - variables del servidor (flash attention, caché KV, Vulkan experimental) explicadas, para que las pruebes tú.
- Tests:
  - `test_llm_factory.py`: parámetros de `ChatOllama`, timeouts por proveedor, alias de `LLM_REQUEST_TIMEOUT` y `physical_cores()`;
  - test del aviso de contexto;
  - los tests de formato de los agentes siguen en verde.

## 4. Riesgos y mitigación

| Riesgo | Mitigación |
|---|---|
| `qwen3:1.7b` no hace bien el *tool calling* | El benchmark marca la salida inválida y se descarta |
| Respuestas demasiado cortas | Medir antes y después con Groq (la misma consulta de B6/B13) y revisarlo tú |
| Vulkan inestable en la Iris Xe | Solo documentado como prueba opcional; no es parte del código |
| El aviso de contexto da falsos positivos | Umbral del 80 %, solo con Ollama |

## 5. Verificación

- **Nube:** pytest completo y ruff.
- **Tu PC:**
  1. `ollama pull` de los 3 modelos (unos 9 GB en total).
  2. `uv run python scripts/benchmark_llm.py` (estimo 20–40 min).
  3. Elegir modelo con la tabla.
  4. Una consulta completa con `LLM_PROVIDER=ollama` y otra con Groq, para comprobar que no empeora.
