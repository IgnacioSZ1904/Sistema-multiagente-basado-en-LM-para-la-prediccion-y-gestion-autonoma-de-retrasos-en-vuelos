# B10 · Evaluación del sistema con LLM (eval set) — 01 Análisis

## 1. Objetivo

Medir con datos cómo se comporta SGIDA de punta a punta y comparar modelos de LLM. Hoy nada comprueba que:

- el agente analítico extrae bien el vuelo (origen, destino, aerolínea, mes y hora);
- se detecta la disrupción cuando toca;
- la respuesta final dice lo que dicen los datos, sin inventar.

Decisión de la auditoría: D7-C. Este análisis es la revisión previa que se acordó hacer antes de empezar.

Lo que aporta:

1. Una tabla «modelo × métricas» para el README y el portfolio.
2. Datos para decidir B11 (supervisor híbrido) y B14 (Qwen local).
3. Una red de seguridad: cambiar un prompt deja de ser «a ojo».

## 2. Estado actual

| Pieza | Situación |
|---|---|
| Tests | 337 en pytest, con el LLM **simulado**. Comprueban el código, no la calidad del LLM |
| Extracción del vuelo | El LLM decide los argumentos de las tools; `_derive_flight_context()` reconstruye el `flight_context` a partir de esas llamadas |
| Supervisor | Determinista (D1-A); el camino depende de lo que extraiga el analítico |
| `is_disruption` | La decide el modelo CatBoost (umbral 0,30) **a partir de lo extraído**. Un fallo del LLM se convierte en un fallo de predicción |
| Telemetría | Logs con ms y tokens por llamada (B13); `stream_query()` da el estado final |
| Proveedor | Groq `openai/gpt-oss-120b` por defecto; Ollama opcional (B14 al final) |
| MLflow | Ya en uso desde B7 (grupo `train`) |

**Restricción clave: los límites gratuitos de Groq.** Una consulta con disrupción consume unos 8.800 tokens (medido el 30/11), y `gpt-oss-120b` permite 200.000 tokens al día. Con 50 consultas completas saldrían unos 440.000 tokens: **no cabe en un día por modelo**. Esto condiciona el diseño (P3).

**Dónde se ejecuta:** en tu PC. Necesita la base de datos real, el modelo y tu `GROQ_API_KEY`. Yo preparo el código y lo pruebo en la nube con el LLM simulado; tú lanzas las ejecuciones reales.

## 3. Conceptos

- **Eval set (conjunto de evaluación):** consultas fijas con su respuesta esperada («gold»). Se ejecutan siempre las mismas para comparar versiones y modelos.
- **Métricas deterministas frente a «LLM como juez»:**
  - Las deterministas comparan campos («¿origen == Orlando, FL?») y son baratas y reproducibles.
  - El juez es otro LLM que puntúa un texto. Es útil para la calidad de la redacción, pero cuesta tokens y tiene su propio sesgo.
- **Fidelidad (*faithfulness*):** que la respuesta final no contradiga los datos del estado. Por ejemplo, dice «86 %» y la probabilidad es 0,86, o no menciona una fecha que no existe.
- **Separar errores:** el «gold» de `is_disruption` se calcula pasando el `flight_context` correcto por el modelo ML. Así, si falla, sabemos si es culpa del LLM (extracción) o del modelo.

## 4. Decisiones (con recomendación)

**P1 · Qué se mide**
- a) Solo lo que dice la auditoría: acierto de extracción, acierto de `is_disruption`, latencia y tokens.
- **b) (recomendada)** a) más:
  - **ruta correcta**: qué agentes se ejecutan;
  - **fidelidad determinista** de la respuesta: las cifras del texto (probabilidad, minutos, severidad) coinciden con el estado;
  - **casos que deben rechazarse**: fuera de dominio e intento de inyección de prompt;
  - **tasa de error y de modo degradado**.
- c) b) más un LLM como juez de la calidad de los borradores. Lo dejaría para más adelante, porque gasta el presupuesto de tokens.

**P2 · El dataset**
- **a) (recomendada)** Unas 50 consultas en `evals/dataset.jsonl`, que redacto yo y revisas tú. Reparto:

  | Bloque | Consultas | Para qué |
  |---|---|---|
  | Vuelo concreto y completo (con y sin disrupción) | 20 | Extracción e `is_disruption` |
  | Vuelo con datos parciales (sin hora, sin aerolínea…) | 8 | Que no invente lo que falta |
  | Consultas generales (rankings, rutas) | 10 | Que no fuerce un vuelo concreto |
  | Variantes de redacción (inglés, abreviaturas IATA, erratas) | 7 | Robustez |
  | Fuera de dominio e inyección de prompt | 5 | Seguridad |

  El «gold» de `is_disruption` no se etiqueta a mano: se calcula con el modelo (ver §3).
- b) Generar las consultas con un LLM. Es más rápido, pero hay riesgo de sesgo hacia el propio modelo.

**P3 · Cómo se ejecuta (por el límite de tokens)**
- a) Siempre de punta a punta. Unas 440.000 tokens por modelo, en dos o tres días.
- **b) (recomendada)** Dos modos en el mismo comando:
  - `--stage extraction`: solo el agente analítico, unos 3.500 tokens por consulta (unos 175.000 en total). Cabe en un día.
  - `--stage full`: el grafo completo, sobre un subconjunto de unas 20 consultas.

  Además, pausa y reanudación (guarda cada resultado al terminarlo) y respeto de los 8.000 tokens/minuto, esperando entre consultas.

**P4 · Modelos a comparar**
- **a) (recomendada)** Varios modelos de Groq, todos con el mismo código:
  - `openai/gpt-oss-120b` (el actual);
  - `openai/gpt-oss-20b`;
  - `llama-3.3-70b-versatile`;
  - `qwen/qwen3-32b`.

  Los nombres exactos se confirman en tu consola de Groq al empezar. Ollama local queda soportado, pero fuera de esta comparación, porque con tu CPU son unos 250 s por llamada; se vuelve a ver en B14.
- b) Solo el modelo actual, para tener una línea base.

**P5 · Herramienta**
- **a) (recomendada)** Un runner propio (`sgida-eval`) que guarda las métricas en **MLflow**, como B7. No añade dependencias ni cuentas, y cada modelo queda como un *run* comparable en la misma interfaz.
- b) Un framework (promptfoo, DeepEval, Ragas o LangSmith). Son estándar, pero añaden una capa nueva y algunos envían datos fuera.

**P6 · Tests y CI**
- **a) (recomendada)** El eval real no va en CI, porque necesita la clave, la base de datos y gasta cuota. En CI sí van los tests del **puntuador** (las funciones que comparan con el gold) con resultados simulados, y una validación del formato del dataset.

**P7 · Entregable**
- **a) (recomendada)** `docs/evaluacion.md` con la tabla comparativa, los fallos típicos de cada modelo y la recomendación de modelo por defecto. Las ejecuciones quedan en MLflow, y la tabla se enlaza desde el README (en B12).

## 5. Riesgos

| Riesgo | Mitigación |
|---|---|
| Cuota de Groq agotada a mitad | Modo por etapas, reanudación y espera entre consultas |
| Respuestas no deterministas (temperature > 0) | Fijar `temperature` en el eval y repetir 2 veces el subconjunto completo para ver la variación |
| Gold mal etiquetado | Lo revisas tú antes de la primera ejecución; los casos dudosos se discuten |
| El modelo ML cambia (otro B7) | El gold de `is_disruption` se recalcula con un comando, no se toca a mano |
| Nombres de modelos de Groq cambiantes | Lista configurable por parámetro, sin fijarla en el código |

## 6. Nota para B11

El supervisor es determinista. B10 mide lo que necesitaría un supervisor con LLM, que es la calidad de extracción y de ruta de cada modelo. Si un modelo saca, por ejemplo, ≥ 95 % de extracción con latencia baja, B11 tendrá datos para justificarse. Si no, se descarta con argumentos.

## 7. Decisiones de Ignacio (30-11-2026)

**1b, 2a, 3b, 5a, 6a, 7a.** P4 queda modificada: se comparan **2 modelos de Groq y `qwen3:1.7b` local**, que ya es viable tras B14 (unos 2,8 min por consulta completa).
