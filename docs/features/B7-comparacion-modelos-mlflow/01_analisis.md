# Análisis: B7-comparacion-modelos-mlflow

## 1. Petición original
> B7 (D4) del backlog: "Montar MLflow y un banco de comparación: RF actual frente a LightGBM frente a CatBoost, binario `delay>15` calibrado, con features nuevas. Elegir el mejor y escribir la *model card*."

## 2. Objetivo
Que la elección del modelo de retrasos esté **justificada con datos reproducibles**: varios algoritmos entrenados con los mismos datos, comparados con las mismas métricas, registrados en MLflow, y una *model card* que explique qué hace el modelo elegido, cómo se evaluó y cuáles son sus límites. De paso, que el artefacto deje de pesar 3,7 GB.

## 3. Estado actual

### 3.1 Qué hay hoy (`pipeline/train.py`, evolutivo prediccion-ml-real)
| | |
|---|---|
| Modelos | `RandomForestRegressor` (minutos de retraso salida+llegada) + `RandomForestClassifier` (causa dominante) |
| Features | aerolínea, origen, destino, mes, hora programada, distancia (6) |
| Datos | 1M vuelos de 2018-2022 para entrenar, 300k de 2023 para evaluar (split temporal) |
| `is_disruption` | No tiene modelo: `minutos predichos > 15` |
| `confidence` | Dispersión entre los árboles del bosque, normalizada. No es una probabilidad |
| Resultado | MAE llegada 24,3 min frente a 25,3 del heurístico (≈4 % mejor) |
| Artefacto | `delay_model.joblib` de **3,7 GB** (150 árboles de profundidad 20) |
| Registro | Ninguno: las métricas se imprimen por pantalla y se copiaron a mano a `model_evaluacion.md` |

### 3.2 Quién usa la predicción
- `analytical_agent._derive_delay_prediction_ml` construye `DelayPrediction` (minutos, `is_disruption`, `confidence`, `main_cause`).
- `disruption_agent._compute_severity` usa **los minutos** de llegada (≥30, ≥60, >120) para la severidad. Por eso hace falta seguir prediciendo minutos, no solo sí/no.
- El supervisor decide si ir al agente de disrupciones con `is_disruption`.
- Si el modelo no existe o falla, se usa el heurístico SQL (se mantiene).

### 3.3 Problemas
1. **`is_disruption` sale de un regresor de minutos.** El regresor minimiza el error medio, así que tiende a predecir cerca de la media (≈12-15 min): una ruta con un 40 % de vuelos muy retrasados puede salir «sin disrupción». Lo que de verdad se quiere saber es **la probabilidad de retraso > 15 min**, y eso es un problema de clasificación.
2. **`confidence` no es una probabilidad**: un 0,85 no significa «85 % de acierto».
3. **No se compararon alternativas**: RF se eligió sin probar otras familias.
4. **3,7 GB**: tarda en cargar, no cabe en git ni en una imagen Docker razonable (B8).
5. **Métricas no reproducibles**: no queda registro de qué datos, parámetros y versión produjeron cada modelo. Se nota ya: el modelo se guardó con scikit-learn 1.9.0 y ahora hay 1.9.1 (los avisos de la suite).

### 3.4 Conceptos
- **LightGBM / CatBoost**: *gradient boosting*. En lugar de muchos árboles independientes promediados (RF), entrena árboles pequeños en secuencia, cada uno corrigiendo el error de los anteriores. Suelen ser más precisos que RF en datos tabulares, mucho más rápidos y generan modelos de pocos MB. Ambos manejan categóricas de forma nativa (no hace falta convertir «Chicago, IL» en un número arbitrario como hace hoy `OrdinalEncoder`). CatBoost es más lento de entrenar pero muy robusto con categóricas de muchos valores (hay ~350 ciudades).
- **Calibración**: un clasificador está calibrado si, de los vuelos a los que da un 30 %, se retrasan ≈30 %. Se mide con el **Brier score** (error cuadrático de la probabilidad; menor es mejor) y con una **curva de calibración**. Se corrige con *isotonic* o *Platt* sobre datos que el modelo no ha visto.
- **ROC-AUC / PR-AUC**: capacidad de ordenar (¿los vuelos retrasados reciben más probabilidad que los puntuales?). PR-AUC es más informativa cuando la clase positiva es minoritaria (≈20 % de vuelos llegan con más de 15 min).
- **MLflow**: herramienta para registrar experimentos. Cada entrenamiento es un *run* con sus parámetros, métricas, gráficos y el modelo resultante. `mlflow ui` abre una web local para compararlos. Todo se guarda en ficheros locales (no hace falta servidor).
- **Model card**: documento estándar (Mitchell et al., 2019) que describe un modelo: uso previsto, datos, métricas, límites y riesgos.
- **Fuga de datos (*data leakage*)**: usar información del periodo de evaluación (o del futuro) al entrenar. Las features nuevas de tipo «tasa histórica de retraso de la ruta» deben calcularse **solo con los años de entrenamiento**.

## 4. Alcance
### Dentro
- Nuevo pipeline de entrenamiento: carga de datos, features, varios modelos, calibración, evaluación y registro en MLflow.
- Comparación sobre los mismos datos y métricas, incluido el heurístico como referencia.
- Elegir el mejor, guardarlo como artefacto nuevo y adaptar `analytical_agent` para usarlo (mismo contrato `DelayPrediction`, ver P8).
- Model card en `docs/`.
- Tests con datos sintéticos (como hoy).
- Reentrenar elimina los avisos de versión de scikit-learn.

### Fuera
- Búsqueda exhaustiva de hiperparámetros (Optuna): se puede hacer después si la comparación lo justifica.
- Servir el modelo como servicio aparte o registrar en MLflow Model Registry con servidor.
- Datos externos (meteorología real, festivos de otros países).
- Cambiar los agentes o el supervisor más allá de leer la nueva predicción.

## 5. Riesgos
| Riesgo | Prob. | Impacto | Mitigación |
|---|---|---|---|
| El entrenamiento tarda mucho en tu CPU (3 familias × varias tareas) | Media | Medio | Muestra de 1M (como hoy), boosting con parada temprana; RF con menos árboles. Estimo 15-40 min en total; lo mido con una muestra pequeña antes |
| Fuga de datos en las features históricas | Media | Alto | Se calculan solo con 2018-2021 (train); test unitario que lo comprueba |
| Dependencias pesadas (MLflow arrastra muchas) | Alta | Bajo | Grupo de dependencias aparte (`train`), no se instala para usar la API |
| El modelo nuevo no mejora al actual | Baja | Medio | Se documenta y se elige igualmente por tamaño y calibración; RF entra en la comparación |
| Las ciudades duplicadas por mayúsculas («CONCORD, NC») | Baja | Bajo | Normalizar a mayúsculas en features (hallazgo de B4) |
| El entrenamiento solo puede correr en tu PC (los datos completos no están en la nube) | — | — | Escribo y pruebo el código en la nube con datos sintéticos; el entrenamiento real lo lanzo en tu PC por Remote Control |

## 6. Preguntas abiertas (decididas por Ignacio el 2026-11-29: todas según la recomendación, P4-b)
- [x] **P1. Qué se predice → (a).** (a) **Clasificador binario calibrado** `P(retraso llegada > 15 min)` para `is_disruption`, **más un regresor** de minutos (lo necesita la severidad) y el clasificador de causa. (b) Solo regresión, como hoy, cambiando de algoritmo. (c) Solo el binario. *Recomiendo (a)*: resuelve los problemas 1 y 2 sin romper la severidad.
- [x] **P2. Qué se compara → (a).** (a) **Heurístico + RF actual + LightGBM + CatBoost**, más una regresión logística como suelo mínimo para el binario. (b) Solo LightGBM y CatBoost. *Recomiendo (a)*: sin el RF actual y el heurístico en la misma tabla no se puede afirmar que el cambio mejora algo.
- [x] **P3. Registro de experimentos → (a).** (a) **MLflow local** (carpeta `mlruns/`, fuera de git) en un grupo de dependencias `train`. (b) Sin MLflow: un JSON y un informe Markdown por ejecución. *Recomiendo (a)*: es lo que decidiste en D4, es estándar en la industria y suma en el CV; (b) es más ligero pero reinventa lo mismo.
- [x] **P4. Features nuevas → (b).** (a) Solo **históricas sin fuga**: tasa de retraso y retraso medio de la ruta, del aeropuerto de origen, de la aerolínea y de la franja horaria, calculadas con los años de entrenamiento. (b) Además **de calendario**: día de la semana y cercanía a festivos de EE. UU. (si el operador no da fecha, el modelo las recibe como «desconocido»). (c) Las 6 de hoy. *Recomiendo (b)*: el día de la semana y los festivos pesan mucho en retrasos, y LightGBM/CatBoost manejan los valores ausentes.
- [x] **P5. Datos y validación → (a).** (a) **Train 2018-2021, validación 2022** (parada temprana y calibración), **test 2023** (solo para la tabla final), con muestras de 1M/300k/300k. (b) Igual que hoy (train 2018-2022, test 2023) y calibrar con validación cruzada. *Recomiendo (a)*: la validación también debe ser «futuro» respecto al entrenamiento, y el test queda intacto para la comparación.
- [x] **P6. Hiperparámetros → (a).** (a) **Valores razonables + parada temprana** con validación, y 2-3 variantes por familia. (b) Búsqueda con Optuna. *Recomiendo (a)* ahora: el objetivo es comparar familias; afinar el ganador puede ser otra tarea.
- [x] **P7. Criterio para elegir → (a).** (a) **Métrica principal: Brier score** del binario en test (calibración y acierto a la vez), con PR-AUC y MAE de minutos como secundarias, y **restricciones**: artefacto < 100 MB e inferencia < 50 ms por vuelo. (b) Solo la mejor PR-AUC. *Recomiendo (a)*: el sistema usa la probabilidad como tal (decide disrupciones), así que tiene que estar bien calibrada, y las restricciones evitan otro artefacto de 3,7 GB.
- [x] **P8. Contrato con los agentes → (a).** (a) **Añadir `disruption_probability`** a `DelayPrediction`; `is_disruption = probabilidad ≥ umbral` (0,5 por defecto, configurable) y `confidence = max(p, 1−p)`. Los minutos siguen viniendo del regresor. (b) Sin campo nuevo: `confidence = p`. *Recomiendo (a)*: es explícito y `confidence` sigue significando «cuán segura es la predicción».
- [x] **P9. Model card → (a).** (a) **`docs/model_card.md`** con las tablas y gráficos generados por el script y las secciones de uso previsto, límites y riesgos escritas a mano. (b) Todo a mano. *Recomiendo (a)*: así se regenera al reentrenar.
- [x] **P10. Publicación del modelo → (a).** (añadida a petición de Ignacio: que la API funcione sin entrenar). (a) **Versionar el artefacto en git** si ocupa < ~20 MB. (b) Subirlo como fichero de una *release* de GitHub + comando `sgida-download-model`. *Recomiendo (a)* si el modelo final es pequeño (esperable con boosting); (b) si no.

> Nota para B8: la API también necesita el histórico de vuelos (la vista `flights` lee el Parquet de varios GB, fuera de git). Publicar el modelo no basta para que alguien que clone el repo tenga el sistema completo: B8 debe resolverlo (datos de demo reducidos o descarga del dataset).

## 7. Criterios de aceptación
- [ ] `sgida-train` entrena todas las familias con los mismos datos y registra cada una como run de MLflow.
- [ ] Tabla comparativa (heurístico, RF, LightGBM, CatBoost) en test 2023 con Brier, PR-AUC, ROC-AUC, MAE y tamaño/latencia.
- [ ] Curva de calibración del modelo elegido.
- [ ] El agente analítico usa el modelo nuevo; el heurístico sigue de respaldo.
- [ ] Artefacto < 100 MB; sin avisos de versión de scikit-learn.
- [ ] `docs/model_card.md` completa.
- [ ] Tests con datos sintéticos (features sin fuga, entrenamiento de punta a punta, carga del artefacto); suite y ruff en verde.
