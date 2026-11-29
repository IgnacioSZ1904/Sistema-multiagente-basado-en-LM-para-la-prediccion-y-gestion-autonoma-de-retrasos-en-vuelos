# Devlog: B7-comparacion-modelos-mlflow

## 2026-11-29 — Análisis y planificación
- Decisiones de Ignacio: P1a (probabilidad calibrada + minutos + causa), P2a (heurístico, logística, RF, LightGBM, CatBoost), P3a (MLflow local, grupo `train`), P4b (features históricas sin fuga + calendario que puede faltar), P5a (train 2018-2021, validación 2022, test 2023), P6a (parámetros razonables con parada temprana), P7a (Brier; < 100 MB y < 50 ms), P8a (`disruption_probability`, `confidence = max(p, 1-p)`), P9a (model card semiautomática), P10a (modelo versionado en `models/`, la API funciona sin entrenar).
- Plan validado sin cambios.

## 2026-11-29 — Implementación
Hecho en la copia de la nube y copiado a tu PC.

### Código nuevo
- `sgida/ml/features.py`: tablas de referencia (tasas suavizadas de ruta, aeropuerto, aerolínea y aeropuerto × hora, calculadas solo con 2018-2021), calendario (día de la semana, distancia a festivo) y `build_features` (entrenamiento). `flight_features` hace lo mismo para un solo vuelo con diccionarios (la usa la API).
- `sgida/ml/models.py`: `Preprocessor` (cómo entiende cada familia las categóricas) y `TaskModel` (preprocesado + estimador + calibrador).
- `sgida/ml/predictor.py`: carga el artefacto y devuelve `DelayPrediction`; `None` si falta un dato o la ruta no tiene historial (el agente usa entonces el heurístico).
- `pipeline/training/`: `data.py` (muestras y recuentos en DuckDB), `families.py` (las 5 familias, parada temprana y calibración isotónica), `evaluate.py` (métricas, tamaño, latencia, regla de elección, curva), `model_card.py` + plantilla.
- `pipeline/train.py` reescrito: MLflow (run padre + uno por familia), `--sample-rows` para pruebas, `--families`, `--no-mlflow`.
- `scripts/umbral_disrupcion.py`: % marcado, precisión y recall por umbral en 2022 y 2023.
- `DelayPrediction.disruption_probability`; el heurístico la rellena con su % de vuelos retrasados.
- Tests: `test_ml_features.py`, `test_predictor.py`, `test_training.py` (de punta a punta con datos sintéticos, todas las familias y MLflow). Se elimina `test_delay_model.py`. Suite: 319 tests.

### Decisiones tomadas durante la implementación
- **LightGBM con `eval_set`** (obsoleto en 4.7) porque `eval_X`/`eval_y` falla con etiquetas de texto en el clasificador de causa; se silencia solo ese aviso.
- **Probabilidad recortada a [0,01; 0,99]**: la isotónica da 0 o 1 exactos en zonas con pocos datos.
- **Artefactos de MLflow junto a su base SQLite** (`mlruns/`), para que los tests no ensucien el repo.
- **Latencia** (la primera prueba en tu PC dio 73-176 ms; ningún modelo cumplía): preprocesado una vez por vuelo en vez de cuatro, un solo hilo al predecir (repartir un vuelo entre núcleos cuesta más que hacerlo, sobre todo en Windows) y `flight_features` con diccionarios (≈5 ms → ≈0,5 ms). Un test comprueba con 200 vuelos que da lo mismo que `build_features`. CatBoost pasó de 73 a 10,5 ms.
- **Random Forest con `min_samples_leaf=50`** (único cambio de hiperparámetro respecto al plan): sin él ocupaba 571 MB con 50.000 vuelos y con 1M habría necesitado varios GB de RAM.
- **CatBoost y pyarrow a las dependencias principales.** CatBoost porque la API lo necesita para cargar el modelo. pyarrow porque pandas 3 lo usa para guardar el texto cuando está instalado (lo trae mlflow) y el artefacto no se podía cargar sin él. Lección: el entorno de entrenamiento y el de la API deben tener las mismas librerías de datos.
- **Umbral de disrupción 0,5 → 0,30** (decisión de Ignacio con las tablas de 2022): con 0,5 el modelo no marcaba ningún vuelo.
- **Model card sin rutas de la máquina**: el URI de MLflow se escribe relativo a la raíz.
- `scripts/benchmark_tools.py`: se quita la medida de `_lookup_route_distance`, función eliminada.

## 2026-11-29 — Entrenamiento en tu PC
- Prueba rápida (50.000 vuelos): 4,3 min; tras optimizar la latencia, 3,1 min y gana CatBoost.
- Completo (1M train, 300.000 validación y test): **63 min** (RF 17 min, LightGBM 10 min, CatBoost 30 min).

| Familia | Brier | ROC-AUC | MAE llegada | Tamaño | Latencia | Decisión |
|---|---|---|---|---|---|---|
| Heurístico | 0,2356 | 0,526 | 24,61 | — | — | referencia |
| Logística | 0,1836 | 0,620 | — | — | — | referencia |
| Random Forest | 0,1849 | 0,614 | 23,12 | 549 MB | 75 ms | descartada (tamaño) |
| LightGBM | 0,1847 | 0,615 | 23,21 | 100,4 MB | 32 ms | descartada (tamaño) |
| **CatBoost** | **0,1840** | 0,620 | **23,05** | 27,8 MB (16,5 en disco) | 10,5 ms | **publicada** |

### Lectura
- Todas mejoran la tasa base (≈ 0,189) en un 3 %. Es una señal modesta: con lo que se sabe antes del vuelo, ninguno pasa de ~60 % de probabilidad.
- La logística iguala a CatBoost en el binario; CatBoost gana por minutos, causa y calibración de serie.
- 2023 se retrasó más que 2022 (25,4 % frente a 24,2 %): deriva visible en la curva de calibración.
- Detalle completo en `docs/model_card.md`.
