# B14 · LLM local con Qwen optimizado para CPU — 01 Análisis

## 1. Objetivo

Que `LLM_PROVIDER=ollama` sea una alternativa **usable** a Groq en tu PC (Intel Iris Xe, sin GPU dedicada): todo en local, sin enviar datos fuera y con tiempos razonables.

Hoy, con llama3.1 en CPU, cada llamada tarda entre 40 y 100 s (hasta 250–315 s en algunos casos medidos), así que una consulta completa se va a 4–5 minutos.

B10 (evaluación) irá después y comparará la calidad de Qwen local frente a Groq. B14 se centra en **velocidad y en que funcione bien**.

## 2. Estado actual (tras B13)

| Pieza | Situación |
|---|---|
| Factoría `config/llm.py` | `ChatOllama` con `model`, `base_url`, `temperature`, `num_predict`, `keep_alive` y `timeout` |
| Modelo | `OLLAMA_MODEL=llama3.1` (8B) |
| `keep_alive` | `5m` por defecto |
| **Timeout** | `LLM_REQUEST_TIMEOUT=20` s, **común a los dos proveedores** (ver abajo) |
| Llamadas por consulta | 2–5: analítico con tools (ReAct, hasta 3 turnos), disrupción y comunicación (salida estructurada) |
| Tokens por consulta con disrupción | ≈ 7.100 de entrada y 1.650 de salida (medido con Groq el 30/11). El agente de comunicación genera unos 890 |
| Parámetros de rendimiento | No se fijan `num_ctx` ni `num_thread`; se usan los valores por defecto de Ollama |

**Hallazgo: con Ollama, hoy fallaría por timeout.** B13 dejó un timeout común de 20 s, pensado para Groq, que responde en 1–3 s. Una llamada local en tu CPU tarda bastante más, así que se cortaría y reintentaría. Hay que separarlo (P3).

**Dónde está el tiempo en CPU.** Cada llamada tiene dos fases:

- **Lectura del prompt** (*prompt eval*): es rápida, del orden de cientos de tokens por segundo en un modelo pequeño.
- **Generación** (*eval*): es lenta, del orden de 5–20 tokens por segundo según el tamaño del modelo.

Por eso los 890 tokens que escribe el agente de comunicación pesan mucho más que los 2.400 que lee. Estas cifras son orientativas: las mediremos en tu PC (§5).

## 3. Conceptos

- **Tamaño del modelo (parámetros) y cuantización:**
  - En CPU, la velocidad depende sobre todo de cuántos GB hay que leer de memoria por cada token.
  - Un 4B cuantizado a 4 bits (`q4_K_M`, lo que descarga Ollama por defecto) ocupa unos 2,5 GB; un 8B, unos 5 GB.
  - Grosso modo, el 4B genera al doble de velocidad que el 8B.
- **Qwen3:** familia de modelos de Alibaba con buen *tool calling* (llamada a herramientas) en tamaños pequeños (1,7B, 4B, 8B…), que es justo lo que necesita el agente analítico.
  - Tiene un **modo de razonamiento** (*thinking*): antes de responder escribe un razonamiento interno largo.
  - En CPU eso multiplica la latencia. Ollama permite desactivarlo, y LangChain lo expone como `reasoning=False`.
- **`num_ctx`:** el tamaño de la ventana de contexto. Si es demasiado pequeño, Ollama **recorta el prompt sin avisar**; si es demasiado grande, gasta RAM y tiempo. Nuestro prompt más largo ronda los 2.500 tokens más la salida, así que unos 4.096 basta.
- **`num_thread`:** los hilos de CPU que usa. Lo habitual es poner los núcleos **físicos**, porque los lógicos (hyperthreading) no ayudan e incluso frenan.
- **`keep_alive`:** cuánto tiempo sigue el modelo cargado en RAM tras una llamada. Con 5 min, si pasas un rato sin consultar, la siguiente consulta paga la carga (10–30 s).
- **Variables del servidor de Ollama** (se ponen en Windows, no en SGIDA):
  - `OLLAMA_FLASH_ATTENTION=1` y `OLLAMA_KV_CACHE_TYPE=q8_0`: reducen memoria y a veces aceleran.
  - Algunas versiones de Ollama traen un backend **Vulkan** que podría usar la Iris Xe. Es experimental, así que hay que **medirlo**: no asumo que mejore.

## 4. Decisiones (con recomendación)

**P1 · Qué modelo Qwen**
- **a) (recomendada)** Medir 3 candidatos en tu PC con un script de benchmark y elegir con datos:
  - `qwen3:1.7b`: el más rápido; dudo de su *tool calling*.
  - `qwen3:4b`: mi apuesta por equilibrio.
  - `qwen3:8b`: el de más calidad y el más lento.

  El elegido queda como `OLLAMA_MODEL` por defecto en `.env.example`.
- b) Fijar `qwen3:4b` sin medir.

**P2 · Modo de razonamiento de Qwen3**
- **a) (recomendada)** Desactivarlo (`reasoning=False`) con una variable `OLLAMA_REASONING=false` por defecto. Nuestras tareas son extraer argumentos y redactar con datos dados, no razonar en profundidad.
- b) Dejarlo activo. Puede mejorar algo la calidad, pero multiplica el tiempo.

**P3 · Timeouts por proveedor**
- **a) (recomendada)** `OLLAMA_REQUEST_TIMEOUT` propio, por defecto 300 s, y Groq sigue con 20 s. El timeout común `LLM_REQUEST_TIMEOUT` pasa a `GROQ_REQUEST_TIMEOUT`, en la línea de los prefijos de B13.
- b) Un único timeout más alto para los dos. Con Groq tardaríamos más en detectar un cuelgue.

**P4 · Parámetros de rendimiento**
- **a) (recomendada)** Pasar a `ChatOllama`:
  - `num_ctx` (por defecto 4096);
  - `num_thread` (por defecto, los núcleos físicos detectados);
  - `keep_alive` subido a 30 min.

  Las tres serán configurables en `.env`, con un aviso en el log si el prompt se acerca a `num_ctx`. Las variables del servidor (flash attention, caché KV, Vulkan) se documentan en el README; no las controla SGIDA.
- b) Solo cambiar el modelo y dejar el resto por defecto.

**P5 · Recortar tokens de salida** (ayuda también a Groq con su límite de 8.000 tokens/min)
- **a) (recomendada)** Límite de salida por agente (por ejemplo `LLM_MAX_TOKENS_COMMUNICATION`). Además, revisar el prompt del agente de comunicación para que los borradores sean más cortos. Hay que medir antes y después, y comprobar que los tests de formato siguen pasando.
- b) No tocar los prompts en B14 y dejarlo para B10.

**P6 · Benchmark**
- **a) (recomendada)** Un `scripts/benchmark_llm.py` que lanzas tú. Por cada modelo hace:
  - una llamada de calentamiento;
  - N llamadas representativas: un turno ReAct del analítico, la salida estructurada de disrupción y la de comunicación.

  Mide la lectura del prompt (tokens/s), la generación (tokens/s), la latencia total y si la salida estructurada es válida. Ollama devuelve esos tiempos en cada respuesta. Al final escribe una tabla en Markdown.
- b) Medir a mano con la CLI y anotar.

**P7 · Tests**
- **a) (recomendada)** Unitarios para comprobar:
  - que `ChatOllama` recibe `num_ctx`, `num_thread`, `reasoning` y el timeout;
  - que Groq sigue usando su timeout;
  - la detección de núcleos físicos.

  Sin Ollama real en CI.

## 5. Antes de planificar necesito estos datos de tu PC

Pega la salida de estos comandos (PowerShell):

```powershell
Get-CimInstance Win32_Processor | Select-Object Name, NumberOfCores, NumberOfLogicalProcessors
[math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
ollama --version
ollama list
```

Con la RAM sabremos si `qwen3:8b` cabe con holgura junto al resto (DuckDB, modelo CatBoost, navegador). Con la versión de Ollama, si Qwen3 admite desactivar el razonamiento y si hay backend Vulkan.

## 6. Riesgos

| Riesgo | Mitigación |
|---|---|
| Un modelo pequeño falla en el *tool calling* (no llama a la tool o inventa argumentos) | El benchmark comprueba que la llamada sea válida; si falla, se descarta. El modo degradado ya existe |
| `reasoning=False` no soportado por tu versión de Ollama o de `langchain-ollama` | Comprobarlo con `ollama --version` y fijar versiones mínimas |
| RAM insuficiente con el 8B | Descartarlo según la medida de §5 |
| Mejora menor de lo esperado | Lo dirá el benchmark. Groq sigue siendo el proveedor por defecto (D2) |

## 7. Datos del PC y decisiones (30-11-2026)

- CPU: Intel Core i5-1155G7, **4 núcleos físicos y 8 lógicos**. RAM: **19,7 GB**.
- Ollama **0.40.19**; modelos instalados: `llama3.1` y `llama3`.
- `langchain-ollama` 1.2.0 (del `uv.lock`) admite `reasoning`, `num_ctx` y `num_thread`.
- Con 19,7 GB, `qwen3:8b` (unos 5 GB) cabe con holgura, así que entra en el benchmark.

Decisiones de Ignacio: **1a, 2a, 3a, 4a, 5a, 6a, 7a** (todas las recomendadas).
