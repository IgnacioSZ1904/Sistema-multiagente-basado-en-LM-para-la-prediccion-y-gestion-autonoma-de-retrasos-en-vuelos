# Tareas pendientes: B7-comparacion-modelos-mlflow

> Estado: 🟡 Pendiente de validación
> Última actualización: 2026-11-29

## Bloque 1 — Preparación
- [x] T1.1 — (Ignacio) Commit de B6
- [x] T1.2 — Grupo `train` (mlflow, lightgbm, catboost) y `uv.lock`; comprobar versiones y formato de MLflow

## Bloque 2 — Features e inferencia (`sgida/ml/`)
- [x] T2.1 — `features.py` + tests (sin fuga, suavizado, calendario, normalización)
- [x] T2.2 — `predictor.py` + tests (carga, formato, predicción)

## Bloque 3 — Banco de comparación (`pipeline/training/`)
- [x] T3.1 — `data.py` (muestras y tablas de referencia)
- [x] T3.2 — `families.py` (heurístico, logística, RF, LightGBM, CatBoost; calibración)
- [x] T3.3 — `evaluate.py` (métricas, tamaño, latencia, curva)
- [x] T3.4 — `train.py` (MLflow, elección, guardado) + test de punta a punta
- [x] T3.5 — Plantilla y generador de la model card

## Bloque 4 — Integración
- [x] T4.1 — `DelayPrediction.disruption_probability`, settings y `analytical_agent` sobre `predictor`
- [x] T4.2 — Adaptar tests existentes; suite y ruff en verde; CI con el grupo `train`

## Bloque 5 — Entrenamiento en tu PC
- [x] T5.1 — Copiar a tu PC; `uv sync --group train`; suite
- [x] T5.2 — Prueba rápida (`--sample-rows 50000`) y estimación de tiempo
- [x] T5.3 — Entrenamiento completo
- [ ] T5.4 — (Ignacio) Revisar resultados en `mlflow ui`

## Bloque 6 — Publicación y cierre
- [x] T6.1 — Librería ganadora a dependencias principales (CatBoost, y pyarrow); `models/delay_model.joblib` en el repo
- [ ] T6.2 — Model card final; README; borrar el artefacto antiguo de 3,7 GB (tú)
- [x] T6.4 — Umbral de disrupción elegido con validación: 0,30 (`scripts/umbral_disrupcion.py`)
- [ ] T6.3 — Probar el agente con el modelo nuevo; `99_devlog.md` y comandos git
