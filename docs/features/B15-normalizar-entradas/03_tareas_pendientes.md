# Tareas: B15-normalizar-entradas

- [x] T0 — Rama `feature/B15-normalizar-entradas` (creada por Ignacio sobre B10).
- [x] T1 — `catalog.py`: valores válidos desde la BD (con caché), alias de aerolíneas y carga del CSV IATA. Tests.
- [x] T2 — `normalization.py`: `normalize_airline`, `normalize_city`, `parse_month`, `parse_time` con errores con sugerencias. Tests con los casos reales de B10.
- [x] T3 — `grounded_in_query` (P7) + `normalize_tool_args` por tool. Tests.
- [x] T4 — `get_flight_historical_stats`: `scheduled_dep` como texto, `month` y hora opcionales, `scope`. Test con DuckDB en memoria.
- [x] T5 — Bucle ReAct: aplicar la capa, `ToolMessage` de error y guardar los args normalizados. `_derive_flight_context` con los 5 campos. Tests de integración.
- [x] T6 — Prompt del analítico: formatos y la regla de no inventar.
- [x] T7 — `scripts/build_airport_lookup.py` + `pyproject` (package data). **Pendiente Ignacio:** ejecutarlo y generar `airports_iata.csv`.
- [x] T8 — `evals/dataset_formatos.jsonl` (15 casos). **Pendiente Ignacio:** revisarlo.
- [x] T9 — `sgida-eval run --dataset --tag` y el bloque `formatos` en la validación y el informe. Tests.
- [x] T10 — pytest completo + ruff, README y devlog.
- [ ] T11 — **Ignacio, tras cerrar los runs de B10:** runs `--tag b15` con los 3 modelos en los 2 datasets, informe y conclusiones.
- [ ] T12 — Review HTML y cierre. Fusionar solo después de T11.
