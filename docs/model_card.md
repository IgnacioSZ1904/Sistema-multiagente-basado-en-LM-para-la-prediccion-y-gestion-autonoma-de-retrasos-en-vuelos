# Model card: predicción de retrasos de SGIDA

> Generada automáticamente por `sgida-train` el 2026-11-29T13:58:34+00:00. Las secciones
> marcadas con ✍️ se mantienen a mano en
> `src/sgida/pipeline/training/model_card_template.md`.

## 1. Resumen
| | |
|---|---|
| Modelo publicado | **CatBoost** (`models/delay_model.joblib`, 16.5 MB) |
| Tareas | Probabilidad de llegar con más de 15 min de retraso (calibrada) · minutos de retraso en salida y llegada · causa dominante |
| Uso en SGIDA | `analytical_agent` → `DelayPrediction`: `disruption_probability`, `is_disruption` (p ≥ 0.30), `confidence` = max(p, 1 − p), minutos y causa |
| Respaldo | Si el modelo no está o la ruta no tiene historial, el heurístico SQL (media de la combinación exacta) |
| Latencia | 10.5 ms por vuelo (mediana, CPU) |

## 2. Uso previsto ✍️
- **Para qué**: estimar, para un vuelo programado (aerolínea, ruta, mes, hora y, si se conoce, fecha), el riesgo de retraso en llegada, para que el sistema decida si activar la gestión de disrupciones y con qué severidad.
- **Quién**: operadores de un centro de control, como apoyo a la decisión. La decisión final y cualquier comunicación a pasajeros la toma una persona.
- **Fuera de uso**: no es una predicción en tiempo real (no conoce el tiempo meteorológico, el estado del avión ni retrasos en cascada del día). No debe usarse para decisiones automáticas sin supervisión ni para evaluar a aerolíneas o personas.

## 3. Datos
| | |
|---|---|
| Fuente | BTS (Bureau of Transportation Statistics), vuelos nacionales de EE. UU. 2018-2023 |
| Entrenamiento | 2018-2021 · 1,000,000 vuelos (muestra) |
| Validación | 2022 · 300,000 vuelos (mitad parada temprana, mitad calibración) |
| Test | 2023 · 300,000 vuelos |
| Tasa de retraso > 15 min | train 19.5% · test 25.4% |

- Split **temporal**: el modelo se entrena con el pasado y se evalúa con un año posterior, como en uso real.
- Las tasas históricas (ruta, aeropuerto, aerolínea, aeropuerto × hora) se calculan solo con los años de entrenamiento y se suavizan hacia la tasa global (peso 50 vuelos).
- A un 30 % de los vuelos se les oculta la fecha, para que el modelo sepa predecir cuando el operador no la da.
- Ciudades normalizadas a mayúsculas (el dataset tiene grafías duplicadas como «Concord, NC» / «CONCORD, NC»).

**Features**: `airline`, `origin`, `destination`, `day_of_week`, `month`, `dep_hour`, `distance`, `route_delay_rate`, `route_mean_arr_delay`, `origin_delay_rate`, `airline_delay_rate`, `origin_hour_delay_rate`, `days_to_holiday`

## 4. Comparación (test 2023)
| Familia | Brier | Brier sin calibrar | Brier sin fecha | ROC-AUC | PR-AUC | MAE llegada | MAE salida | F1 causa | Tamaño (MB) | Latencia (ms) | Entreno (s) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Heurístico (actual) | 0.2356 | — | 0.2356 | 0.526 | 0.266 | 24.61 | 23.97 | 0.179 | — | — | 3 |
| Regresión logística | 0.1836 | 0.1870 | 0.1835 | 0.620 | 0.342 | — | — | — | — | — | 6 |
| Random Forest | 0.1849 | 0.1892 | 0.1845 | 0.614 | 0.332 | 23.12 | 22.36 | 0.181 | 549.3 | 75.1 | 1018 |
| LightGBM | 0.1847 | 0.1892 | 0.1845 | 0.615 | 0.334 | 23.21 | 22.43 | 0.197 | 100.4 | 32.0 | 591 |
| CatBoost | 0.1840 | 0.1845 | 0.1842 | 0.620 | 0.340 | 23.05 | 22.22 | 0.165 | 27.8 | 10.5 | 1823 |

Brier: menor es mejor (predecir siempre la tasa base daría ≈ 0.189). ROC-AUC y PR-AUC: mayor es mejor. MAE en minutos. «Sin fecha»: Brier en el mismo test ocultando la fecha a todos los vuelos. Tamaño: artefacto sin comprimir (en disco se guarda comprimido, ver el resumen). El heurístico de esta tabla usa las medias de la muestra de entrenamiento; el de la API consulta todos los vuelos, así que aquí parte con desventaja.

### Elección
Regla (decidida antes de entrenar): menor Brier entre las familias publicables con artefacto < 100 MB y latencia < 50 ms.

| Familia | Decisión |
|---|---|
| Heurístico (actual) | no publicable (referencia de comparación) |
| Regresión logística | no publicable (referencia de comparación) |
| Random Forest | descartada: 549 MB > 100 MB |
| LightGBM | descartada: 100.4 MB > 100 MB |
| CatBoost | elegida: menor Brier entre las candidatas |

### Lectura (entrenamiento del 2026-11-29)
- Todas las familias aprendidas mejoran la tasa base (Brier 0,184 frente a ≈ 0,189, un 3 %) y mucho al heurístico de la tabla (0,236), que con combinaciones exactas sobreajusta.
- Las diferencias entre familias son pequeñas: la **regresión logística iguala a CatBoost** en el binario (0,1836). Con estas features el boosting apenas aporta en la probabilidad; CatBoost se publica porque además predice minutos (mejor MAE) y causa, y cumple tamaño y latencia.
- La fecha (día de la semana, festivos) casi no aporta: «Brier sin fecha» ≈ Brier.
- CatBoost es el único cuya calibración apenas mejora con la isotónica (0,1845 → 0,1840): ya sale bien calibrado.

## 5. Calibración
![Curva de calibración](img/calibration.png)

Cuanto más cerca de la diagonal, más fiable es la probabilidad tal cual: si el modelo dice 30 %, se retrasan ≈ 30 % de esos vuelos.

Las curvas quedan algo por encima de la diagonal: 2023 se retrasó más (25,4 %) que 2022, el año con el que se calibró (deriva).

### Umbral de disrupción: 0,30
El modelo da el riesgo «estructural» del vuelo y casi nunca pasa de 0,5 (máximo 0,59 en 2023): con el umbral inicial de 0,5 no marcaba **ningún** vuelo. El umbral se eligió con **validación (2022)**, nunca con test, con `uv run python scripts/umbral_disrupcion.py` (muestras de 200.000 vuelos):

| Umbral | Marcados 2022 | Precisión 2022 | Recall 2022 | Marcados 2023 | Precisión 2023 | Recall 2023 |
|---|---|---|---|---|---|---|
| 0,20 | 58,8 % | 30,5 % | 74,1 % | 56,1 % | 31,1 % | 68,7 % |
| 0,25 | 43,0 % | 33,5 % | 59,5 % | 38,4 % | 33,6 % | 50,8 % |
| **0,30** | **27,4 %** | **37,6 %** | **42,5 %** | **20,6 %** | **37,1 %** | **30,1 %** |
| 0,35 | 15,5 % | 42,0 % | 26,9 % | 8,6 % | 40,6 % | 13,7 % |
| 0,40 | 10,5 % | 44,9 % | 19,5 % | 4,5 % | 42,2 % | 7,5 % |
| 0,50 | 0,5 % | 54,5 % | 1,1 % | 0,0 % | 32,4 % | 0,0 % |

Tasa real de retraso: 24,2 % (2022) y 25,4 % (2023). Con **0,30** se marca ~1 de cada 4-5 vuelos, que se retrasan 1,5 veces más que la media, y es el umbral más estable entre años (por encima, el % marcado se hunde en 2023 por la deriva). Por tanto `is_disruption` significa «riesgo claramente superior a lo normal», no «se va a retrasar». Se cambia con `DISRUPTION_PROBABILITY_THRESHOLD`.

## 6. Limitaciones y riesgos ✍️
- **Sin información del día**: meteorología, huelgas o retrasos encadenados no están en las features; el modelo da el riesgo «estructural» del vuelo, no el del día concreto.
- **Rutas nuevas o raras**: sin historial en los años de entrenamiento no se predice (se usa el heurístico).
- **Deriva**: el tráfico cambia (p. ej. 2020 por la pandemia está en el entrenamiento). Conviene reentrenar al incorporar datos nuevos y vigilar el Brier.
- **Causa dominante**: es la tarea más débil (muchas clases y desequilibradas); tómese como orientativa.
- **Datos de EE. UU.**: los festivos y patrones no se trasladan a otros países.
- **Poca separación**: con estas features el modelo ordena el riesgo de forma modesta (ROC-AUC ≈ 0,6); mejora a la tasa base, no adivina vuelos concretos.
- **Seguridad**: el artefacto es un `joblib` (ejecuta código al cargarse); solo debe cargarse el del propio repositorio.
- **Entorno**: cargar el artefacto exige las mismas librerías de datos que al entrenar (CatBoost y pyarrow, que pandas usa para el texto); por eso están en las dependencias principales.

## 7. Reproducibilidad
- Comando: `uv sync --group train` y `uv run sgida-train` (necesita `data/analytical_db.duckdb` y el Parquet del dataset).
- Semilla: 42. Todos los parámetros, métricas y gráficos quedan registrados en MLflow (`uv run --group train mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db`).
- Versiones: scikit-learn 1.9.1, lightgbm 4.7.0, catboost 1.2.10, pandas 3.1.1, numpy 2.5.5, mlflow 3.18.0
