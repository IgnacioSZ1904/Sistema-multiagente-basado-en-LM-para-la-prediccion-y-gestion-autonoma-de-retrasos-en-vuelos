# Planificación: B7-comparacion-modelos-mlflow

## 1. Enfoque técnico
`sgida-train` pasa de «entrenar un RandomForest» a un **banco de comparación**:

```
DuckDB (flights)
   │ muestras: train 2018-2021 (1M) · val 2022 (300k) · test 2023 (300k)
   │ tablas de referencia: tasas históricas por ruta/origen/aerolínea/hora (solo 2018-2021)
   ▼
features.py ── mismas funciones en entrenamiento e inferencia ──► sgida/ml/predictor.py (agente)
   ▼
por cada familia (heurístico, logística, RF, LightGBM, CatBoost):
   binario P(retraso > 15) ─ parada temprana (val A) ─ calibración isotónica (val B)
   regresor minutos llegada/salida
   clasificador de causa
   → métricas en test 2023 + tamaño + latencia ──► MLflow (un run por familia)
   ▼
elección: mejor Brier con tamaño < 100 MB y < 50 ms ──► models/delay_model.joblib (en git, P10-a)
                                                     └─► docs/model_card.md + gráfico de calibración
```

## 2. Decisiones de diseño
| Decisión | Alternativas | Justificación |
|---|---|---|
| P1-a, P2-a, P3-a, P4-b, P5-a, P6-a, P7-a, P8-a, P9-a, P10-a | — | Decididas en el análisis |
| **Una sola familia en el artefacto**, elegida por el Brier del binario | La mejor familia en cada tarea | Una sola librería de modelos en tiempo de ejecución. Las métricas de todas las tareas y familias quedan en MLflow y en la model card |
| **Tablas de referencia con todos los vuelos de 2018-2021** (SQL agregado en DuckDB), suavizadas | Calcularlas con la muestra de 1M | Con 20M+ vuelos, la contribución de un vuelo de la muestra a la media de su ruta es despreciable. El **suavizado** (media ponderada con la tasa global, peso 50 vuelos) evita que una ruta con 2 vuelos tenga tasa 0 % o 100 % |
| **Las tablas de referencia van dentro del artefacto** | Consultarlas en DuckDB en cada predicción | El modelo se basta solo (también la distancia de cada ruta). Coherente con P10: el modelo funciona sin el dataset |
| **Mismo código de features para entrenar e inferir** (`sgida/ml/features.py`) | Reescribirlas en el agente, como hoy | Garantiza que el modelo recibe en producción exactamente lo que vio al entrenar (si no, se degrada sin avisar: *training-serving skew*) |
| **Calendario «desconocido» en el 30 % de las filas de entrenamiento** | Siempre con fecha | El operador no siempre da fecha. Si el modelo nunca ha visto el caso «sin fecha», su predicción en ese caso es impredecible |
| **Festivos con `pandas.tseries.holiday.USFederalHolidayCalendar`** | Librería `holidays` | Ya viene con pandas: sin dependencia nueva |
| **Validación 2022 dividida en dos mitades**: A (parada temprana), B (calibración) | Usar la misma para las dos | Si se calibra con los mismos datos que decidieron cuándo parar, la calibración sale optimista |
| **Calibración isotónica para todas las familias** | Solo la ganadora | Comparación justa; se registra el Brier antes y después |
| **Heurístico como «familia»**: probabilidad = `pct_over_threshold` de la combinación exacta en train (la que ya calcula la tool), minutos = media | Solo las métricas antiguas | Es lo que el sistema usa como respaldo: tiene que estar en la misma tabla |
| **Ciudades en mayúsculas** en las features | Dejarlas tal cual | Une «CONCORD, NC» y «Concord, NC» (hallazgo de B4) |
| **MLflow con SQLite** (`mlruns/mlflow.db`, artefactos en `mlruns/`) | Almacén de ficheros | Es el formato que recomienda MLflow 3; configurable con `MLFLOW_TRACKING_URI` |
| **`mlflow`, `lightgbm` y `catboost` en el grupo `train`**; la librería ganadora pasa a las dependencias principales | Todo en las principales | La API solo necesita la librería del modelo elegido |
| **Artefacto en `models/delay_model.joblib`** (raíz, versionado) | Seguir en `data/models/` (ignorado por git) | P10-a. `Settings.DELAY_MODEL_PATH` apunta ahí por defecto. Un `joblib` ejecuta código al cargarse: solo se cargan modelos del propio repositorio |
| **Artefacto con versión de formato** (`format_version: 2`) | Sin versión | El agente rechaza (y cae al heurístico) un artefacto antiguo en vez de fallar raro |
| **El modelo publicado es el entrenado con 2018-2021** (el mismo que se evaluó) | Reentrenar con 2018-2023 tras elegir | Lo que se publica es exactamente lo que dice la model card. Reentrenar con todo queda como mejora futura documentada |

## 3. Features
| Feature | Tipo | Origen | En inferencia |
|---|---|---|---|
| `airline`, `origin`, `destination` | categórica | vuelo | siempre |
| `month`, `dep_hour` | numérica | vuelo | siempre |
| `distance` | numérica | tabla de rutas del artefacto | siempre (si la ruta existe) |
| `route_delay_rate`, `route_mean_arr_delay` | numérica | tablas 2018-2021 | siempre |
| `origin_delay_rate`, `airline_delay_rate`, `origin_hour_delay_rate` | numérica | tablas 2018-2021 | siempre |
| `day_of_week` | categórica | `FlightDate` | solo si hay fecha |
| `days_to_holiday` (−7..7, recortado) | numérica | calendario de festivos | solo si hay fecha |

Las categóricas van nativas en LightGBM y CatBoost. Para la logística y el RF se codifican (one-hot de aerolínea y día; las ciudades solo entran a través de sus tasas).

## 4. Familias y configuración (P6-a)
| Familia | Binario | Minutos (llegada y salida) | Causa |
|---|---|---|---|
| Heurístico | `pct_over_threshold` de la combinación | media de la combinación | causa dominante de la combinación |
| Logística | `LogisticRegression` sobre features numéricas | — (no aplica) | — |
| RF | configuración actual (150 árboles, prof. 20) | ídem | ídem |
| LightGBM | ~2000 iteraciones máx., parada temprana 50, `num_leaves` 63 | ídem, objetivo L2 | ídem, multiclase |
| CatBoost | ~2000 iteraciones máx., parada temprana 50, prof. 8 | ídem | ídem |

Opciones de `sgida-train`: `--sample-rows` (para la prueba rápida), `--families` (subconjunto) y `--no-mlflow`.

## 5. Métricas registradas (por familia)
- Binario: **Brier** (antes y después de calibrar), PR-AUC, ROC-AUC, *log loss*, precisión y *recall* con umbral 0,5.
- Minutos: MAE y RMSE de llegada y salida.
- Causa: *accuracy* y F1 macro.
- Tamaño del modelo serializado (MB), latencia media de una predicción (ms) y tiempo de entrenamiento.
- Parámetros, filas y años de cada conjunto, semilla y versiones de las librerías.
- Gráfico: curva de calibración.

## 6. Cambios por módulo
### Nuevo: `src/sgida/ml/`
- `features.py`: tablas de referencia, calendario, normalización y construcción de la matriz. La usan el entrenamiento y la inferencia.
- `predictor.py`: carga el artefacto (comprueba `format_version`) y `predict(flight_context) -> DelayPrediction | None`.

### `src/sgida/pipeline/` (se reorganiza `train.py`)
- `training/data.py`: muestras de DuckDB y SQL de las tablas de referencia.
- `training/families.py`: una función por familia que entrena las 3 tareas.
- `training/evaluate.py`: métricas, tamaño, latencia y curva de calibración.
- `training/model_card.py`: rellena la plantilla `docs/model_card.template.md` → `docs/model_card.md`.
- `train.py`: orquesta el proceso, MLflow, la elección y el guardado. Sigue siendo `sgida-train`.

### `graph/state.py` y agentes
- `DelayPrediction.disruption_probability: float` (P8-a).
- `analytical_agent`: usa `ml.predictor`. El heurístico rellena `disruption_probability = pct_over_threshold / 100`.
- `settings.py`: `DELAY_MODEL_PATH` → `models/delay_model.joblib`; nuevo `DISRUPTION_PROBABILITY_THRESHOLD` (0,5).

### Proyecto
- `pyproject.toml`: grupo `train`; la librería ganadora pasa a las principales. `uv.lock` regenerado.
- `.gitignore`: `mlruns/`.
- CI: `uv sync --locked --group train` (los tests de entrenamiento necesitan las librerías).

## 7. Tests (datos sintéticos)
- Features: sin fuga (las tablas solo usan los años de train), suavizado, calendario con y sin fecha, ciudades normalizadas, la misma matriz desde el entrenamiento y desde `flight_context`.
- Entrenamiento de punta a punta con muestra pequeña y pocas iteraciones (LightGBM y CatBoost incluidos), con MLflow en una carpeta temporal.
- Regla de elección: gana el mejor Brier y se descarta lo que supera los límites.
- Predictor: carga el artefacto, rechaza un formato antiguo y el agente cae al heurístico.
- Se adaptan `test_delay_model.py`, los tests del agente analítico y los de `DelayPrediction`.

## 8. Ejecución en tu PC
1. Prueba rápida (`--sample-rows 50000`) para medir tiempos y estimar el total.
2. Entrenamiento completo por Remote Control (PC encendido; estimación tras el paso 1).
3. Reviso los resultados contigo (`uv run mlflow ui`) antes de publicar el modelo.
