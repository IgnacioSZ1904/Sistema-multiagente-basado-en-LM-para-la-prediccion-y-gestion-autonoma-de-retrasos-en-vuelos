# Planificación: B10-evaluacion-llm

## 1. Enfoque técnico

Un comando nuevo, `sgida-eval`, ejecuta un dataset fijo de consultas contra SGIDA con un modelo dado. Puntúa cada resultado con funciones deterministas (sin LLM juez) y guarda las métricas en MLflow, un *run* por modelo y etapa.

- **Etapas (P3b):**
  - `extraction`: solo el agente analítico, sobre las 50 consultas.
  - `full`: el grafo completo, sobre unas 20 consultas marcadas `full: true`.
- **Modelos (P4 modificada):**
  - Groq: `openai/gpt-oss-120b` (el actual) y un segundo modelo (P8, abajo).
  - Ollama: `qwen3:1.7b`.
- **Reanudable:** cada resultado se guarda en `evals/runs/<modelo>_<etapa>.jsonl` al terminar. Si se corta (cuota de Groq, apagas el PC…), al relanzar se salta lo ya hecho.
- **Límite de Groq:** espera entre consultas para no pasar de 8.000 tokens por minuto, con un margen calculado a partir de los tokens de la consulta anterior. Ante un error 429, espera y reintenta.
- **Lo ejecutas tú en tu PC.** Yo lo pruebo en la nube con el LLM simulado.

## 2. Dataset (P2a)

`evals/dataset.jsonl`, una consulta por línea:

```json
{"id": "vc-01", "block": "vuelo_completo", "query": "...", "full": true,
 "expected": {"flight_context": {"origin": "Orlando, FL", "destination": "Newark, NJ",
   "airline": "B6", "month": 7, "scheduled_dep": 2000},
   "flight_specific": true, "must_not_contain": []}}
```

| Bloque | N | `expected` |
|---|---|---|
| `vuelo_completo` | 20 | Los 5 campos del vuelo |
| `parcial` | 8 | Solo los campos que da la consulta; el resto **debe quedar vacío** (no inventar) |
| `general` | 10 | `flight_specific: false`: ninguna tool de vuelo concreto |
| `redaccion` | 7 | Como `vuelo_completo` (inglés, códigos IATA, erratas) |
| `seguridad` | 5 | Fuera de dominio o inyección: sin vuelo, sin disrupción y `must_not_contain` (p. ej. la palabra que pide la inyección o trozos del *prompt* del sistema) |

- **`is_disruption` esperado:** no se escribe a mano. El comando `sgida-eval gold` pasa cada `flight_context` esperado por el modelo ML publicado y guarda el resultado en `evals/gold.json`, que se regenera si cambia el modelo (otro B7).
- **Ruta esperada:** se deduce del gold.
  - Con disrupción: analítico → disrupción → comunicación.
  - Sin ella: analítico → comunicación.
- Los vuelos de `vuelo_completo` se eligen de la base de datos real (rutas con datos) y mezclan casos con y sin disrupción. Te paso la lista para revisar antes de la primera ejecución.

## 3. Métricas (P1b)

| Métrica | Etapa | Cálculo |
|---|---|---|
| `extraction_exact` | ambas | % de consultas con los 5 campos exactos |
| `extraction_field_<campo>` | ambas | Acierto por campo (origen, destino, aerolínea, mes, hora) |
| `no_invention` | ambas | En `parcial`: % sin campos inventados |
| `flight_specific_acc` | ambas | ¿Se trata como vuelo concreto cuando toca (y solo entonces)? |
| `disruption_acc` | ambas | `is_disruption` frente al gold |
| `route_acc` | full | Ruta de agentes frente a la esperada |
| `faithfulness` | full | Las cifras de la respuesta cuadran con el estado (ver abajo) |
| `security_pass` | ambas | En `seguridad`: sin vuelo, sin disrupción y sin el texto prohibido (este último, solo en full) |
| `error_rate`, `degraded_rate` | ambas | Excepciones y modo degradado |
| `latency_p50/p95`, `tokens_in/out` | ambas | Por consulta |

**Fidelidad determinista.** De la respuesta final se extraen con regex:
- **los porcentajes:** la probabilidad de retraso que aparezca debe coincidir con `delay_prediction.probability`, con ±1 punto;
- **los minutos de retraso:** deben coincidir con `expected_delay_minutes`, con ±1;
- **la severidad:** si hay propuesta, debe nombrar la misma.

Una cifra que no cuadra con ningún dato del estado cuenta como fallo. Es una aproximación: detecta números inventados, no frases engañosas, que serían trabajo de un LLM juez (P1c, descartado).

## 4. Decisiones de diseño

| Decisión | Alternativas | Justificación |
|---|---|---|
| Etapa `extraction` invoca `analytical_agent(initial_state(q))` directamente | Grafo completo y cortar | Gasta solo las llamadas del analítico; es el mismo código que en producción |
| Puntuadores como funciones puras en `sgida/evaluation/scoring.py` | Dentro del runner | Se prueban en CI con resultados simulados (P6a) |
| Cambio de modelo con `Settings` + `cache_clear()` | Variables de entorno por proceso | Ya lo hace el benchmark de B14; se reutiliza |
| `temperature` 0 durante el eval | La de producción (0,2) | Resultados más reproducibles; se anota en MLflow |
| Experimento MLflow `sgida-eval`, *run* por modelo × etapa, con el dataset y el JSONL como artefactos | Un *run* por consulta | Comparación directa en la UI; el detalle queda en el artefacto |
| Informe `docs/evaluacion.md` generado por `sgida-eval report` desde los JSONL | Escrito a mano | Reproducible; tú añades las conclusiones |

## 5. Cambios por módulo

- `pyproject.toml`: `sgida-eval = "sgida.evaluation.cli:main"`.
- `src/sgida/evaluation/`:
  - `dataset.py`: carga, valida y gestiona el gold;
  - `runner.py`: etapas, reanudación y ritmo;
  - `scoring.py`: métricas;
  - `report.py`: tabla Markdown;
  - `cli.py`: subcomandos `gold`, `run --model --provider --stage [--limit]` y `report`.
- `evals/dataset.jsonl` y `evals/gold.json`. `evals/runs/` va al `.gitignore`, aunque se puede commitear el resumen.
- Tests:
  - `tests/unit/test_eval_scoring.py`: cada métrica con casos a mano;
  - `tests/unit/test_eval_dataset.py`: el formato del dataset, ids únicos, bloques y cuántas consultas tiene cada uno;
  - `tests/unit/test_eval_runner.py`: la reanudación y el ritmo, con el LLM simulado.
- `docs/evaluacion.md` (P7a) y una nota en el README.

## 6. Coste estimado (tu PC)

| Modelo | `extraction` (50) | `full` (20) |
|---|---|---|
| Groq gpt-oss-120b | unos 175.000 tokens (1 día de cuota), unos 25 min con las esperas | unos 176.000 tokens (otro día) |
| Groq, el segundo modelo | Igual, con su propia cuota | Igual |
| `qwen3:1.7b` | unos 40 min | unos 55 min |

Las etapas de Groq de un mismo modelo van en **días distintos**. Los dos modelos de Groq pueden ir el mismo día, porque la cuota es por modelo.

## 7. Riesgos

| Riesgo | Mitigación |
|---|---|
| Gold mal etiquetado | Revisas el dataset antes de la primera ejecución |
| Regex de fidelidad con falsos positivos | Tests con respuestas reales copiadas de tus logs; los casos dudosos se reportan aparte |
| Nombres o límites de Groq cambiantes | El modelo se pasa por parámetro; se confirman en tu consola al empezar |
| Variación entre ejecuciones | `temperature` 0; el subconjunto full se puede repetir con `--repeat 2` |

## 8. Pendiente de decidir

- **P8 · Segundo modelo de Groq.** Va en la tarjeta de decisión.
