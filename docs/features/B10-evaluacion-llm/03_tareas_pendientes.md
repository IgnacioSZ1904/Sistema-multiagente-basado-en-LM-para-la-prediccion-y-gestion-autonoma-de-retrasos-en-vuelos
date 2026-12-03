# Tareas pendientes: B10-evaluacion-llm

- [x] T1. `scoring.py`: métricas de extracción, `no_invention`, `flight_specific`, disrupción, ruta, fidelidad y seguridad, con sus tests.
- [x] T2. `dataset.py`: esquema y validación, más el test del dataset.
- [x] T3. `evals/dataset.jsonl`: 50 consultas. Los vuelos se eligen con consultas a la base de datos que lanzas tú (te paso el comando).
- [x] T4. **Tú:** revisar el dataset (dado por bueno al cierre, 03-12).
- [x] T5. `sgida-eval gold`: `is_disruption` esperado a partir del modelo ML.
- [x] T6. `runner.py`: etapas `extraction` y `full`, reanudación, ritmo para Groq y reintento ante 429, con tests simulados.
- [x] T7. MLflow: experimento `sgida-eval`, parámetros, métricas y artefactos.
- [x] T8. `report.py` y `sgida-eval report`, que genera `docs/evaluacion.md`.
- [x] T9. Entrada en `pyproject`, `.gitignore`, README y verificación en la nube (pytest y ruff). Copiar a tu PC.
- [x] T10. **Tú:** ejecuciones (gold, luego extraction y full por modelo) y pegar el resumen.
- [x] T11. Conclusiones en `docs/evaluacion.md`, `99_devlog.md`, backlog y memoria.
