# Tareas pendientes: B11-supervisor-hibrido

- [x] T0. Se trabaja directamente en main (decisión de Ignacio, 03-12: sin ramas).
- [x] T1. `SUPERVISOR_MODE` en settings y `.env.example`; `EXPLORATORY_TOOLS` y `FLIGHT_TOOLS` en `analytical_tools.py`.
- [x] T2. `intent_prompt.py` + `intent_classifier.py` (`IntentOutput`, `classify_intent`, normalización B15, fallback), con tests.
- [x] T3. Estado: campo `intent` e `initial_state`.
- [x] T4. Supervisor y router: clasificación en la primera pasada, `intent_to_node`, modo determinista y docstrings, con tests.
- [x] T5. Analítico: tools por intención y ruta directa sin ReAct con vuelo completo, con tests.
- [x] T6. Comunicación: respuesta fija para `fuera_de_dominio`, con test.
- [x] T7. Eval: `expected_intent`, `intent_ok`, etapa `intent`, `intent` en los registros de `full` y columna en el informe, con tests.
- [x] T8. Verificación en la nube (pytest y ruff) y copia a tu PC.
- [x] T9. **Tú:** pytest en tu PC y una prueba manual con Groq (una consulta de cada tipo).
- [x] T10. README, docstrings y devlog.
- [x] T11. **Tú:** mediciones (etapa `intent` y `full --tag b11` con los 3 modelos) y `sgida-eval report`.
- [x] T12. Conclusiones, decisión de P6 (modo con Ollama), backlog y memoria. Review HTML de cierre.

T11: por decisión de Ignacio, solo la etapa `intent`; la `full` va a la tanda final. T12: la decisión de P6 queda para esa tanda.
