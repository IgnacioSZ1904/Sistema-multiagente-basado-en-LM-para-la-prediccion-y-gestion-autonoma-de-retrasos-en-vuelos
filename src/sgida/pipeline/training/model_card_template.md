# Model card: predicción de retrasos de SGIDA

> Generada automáticamente por `sgida-train` el $generated_at. Las secciones
> marcadas con ✍️ se mantienen a mano en
> `src/sgida/pipeline/training/model_card_template.md`.

## 1. Resumen
| | |
|---|---|
| Modelo publicado | **$family** (`models/delay_model.joblib`, $size_mb MB) |
| Tareas | Probabilidad de llegar con más de $threshold_minutes min de retraso (calibrada) · minutos de retraso en salida y llegada · causa dominante |
| Uso en SGIDA | `analytical_agent` → `DelayPrediction`: `disruption_probability`, `is_disruption` (p ≥ $probability_threshold), `confidence` = max(p, 1 − p), minutos y causa |
| Respaldo | Si el modelo no está o la ruta no tiene historial, el heurístico SQL (media de la combinación exacta) |
| Latencia | $latency_ms ms por vuelo (mediana, CPU) |

## 2. Uso previsto ✍️
- **Para qué**: estimar, para un vuelo programado (aerolínea, ruta, mes, hora y, si se conoce, fecha), el riesgo de retraso en llegada, para que el sistema decida si activar la gestión de disrupciones y con qué severidad.
- **Quién**: operadores de un centro de control, como apoyo a la decisión. La decisión final y cualquier comunicación a pasajeros la toma una persona.
- **Fuera de uso**: no es una predicción en tiempo real (no conoce el tiempo meteorológico, el estado del avión ni retrasos en cascada del día). No debe usarse para decisiones automáticas sin supervisión ni para evaluar a aerolíneas o personas.

## 3. Datos
| | |
|---|---|
| Fuente | BTS (Bureau of Transportation Statistics), vuelos nacionales de EE. UU. 2018-2023 |
$data_rows

- Split **temporal**: el modelo se entrena con el pasado y se evalúa con un año posterior, como en uso real.
- Las tasas históricas (ruta, aeropuerto, aerolínea, aeropuerto × hora) se calculan solo con los años de entrenamiento y se suavizan hacia la tasa global (peso $smoothing_weight vuelos).
- A un $date_mask_pct % de los vuelos se les oculta la fecha, para que el modelo sepa predecir cuando el operador no la da.
- Ciudades normalizadas a mayúsculas (el dataset tiene grafías duplicadas como «Concord, NC» / «CONCORD, NC»).

**Features**: $features

## 4. Comparación (test $test_year)
$comparison_table

Brier: menor es mejor (predecir siempre la tasa base daría ≈ $baseline_brier). ROC-AUC y PR-AUC: mayor es mejor. MAE en minutos. «Sin fecha»: Brier en el mismo test ocultando la fecha a todos los vuelos. Tamaño: artefacto sin comprimir (en disco se guarda comprimido, ver el resumen). El heurístico de esta tabla usa las medias de la muestra de entrenamiento; el de la API consulta todos los vuelos, así que aquí parte con desventaja.

### Elección
Regla (decidida antes de entrenar): menor Brier entre las familias publicables con artefacto < $max_mb MB y latencia < $max_ms ms.

$selection_table

## 5. Calibración
![Curva de calibración]($calibration_image)

Cuanto más cerca de la diagonal, más fiable es la probabilidad tal cual: si el modelo dice 30 %, se retrasan ≈ 30 % de esos vuelos.

**Con el umbral de disrupción ($probability_threshold)** el modelo publicado marca como disrupción el $winner_positive_rate % de los vuelos de test; de ellos se retrasan de verdad el $winner_precision % (precisión), y detecta el $winner_recall % de los retrasos (recall). Bajar el umbral (`DISRUPTION_PROBABILITY_THRESHOLD`) detecta más retrasos a costa de más falsas alarmas.

El umbral se elige con validación (2022), nunca con test, usando `uv run python scripts/umbral_disrupcion.py` (% de vuelos marcados, precisión y recall para varios umbrales). Como el modelo da el riesgo «estructural» del vuelo, rara vez pasa de 0,5: `is_disruption` significa «riesgo claramente superior a lo normal», no «se va a retrasar».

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
- Semilla: $random_state. Todos los parámetros, métricas y gráficos quedan registrados en MLflow (`uv run mlflow ui --backend-store-uri $tracking_uri`).
- Versiones: $library_versions
