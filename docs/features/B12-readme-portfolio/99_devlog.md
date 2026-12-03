# Devlog: B12-readme-portfolio

## [2026-12-03 19:20] Inicio del evolutivo

Análisis escrito (`01_analisis.md`). Hallazgos: enlace roto a `AGENTS.md` (la metodología está en `CLAUDE.md`, ignorado por git), datos desactualizados (frontend en TypeScript desde B9, `api.js` ya no existe, «tiempo real»), sin resultados, diagrama, limitaciones ni licencia.

## [2026-12-03 19:48] Análisis aprobado

Decisiones: 1B, 2A (solo español), 3A, 4A, 5C (sin demo), 6A, 7A, 9B (revisión manual). P8: todos los derechos reservados, porque el TFG pertenece también a la UMA; el `LICENSE` y el README lo explican. El repositorio es público; LinkedIn se añadirá más adelante.

## [2026-12-03 19:50] Plan aprobado («primero termina»)

## [2026-12-03 20:10] T1-T4 completadas

- T1 `docs/guia-desarrollo.md`: todo lo operativo del README antiguo, con índice. Cambios: enlaces relativos ajustados a `docs/`, `api.js` sustituido por `VITE_API_BASE_URL` y enlace a `frontend/README.md`, tamaño de la BD corregido (~39 MB desde B23) y el ahorro de tokens (B16) en su propia sección.
- T2 `docs/metodologia.md`: el ciclo que seguimos de verdad (sin las fases de la plantilla que no se usan), reglas, uso del asistente de IA y tres evolutivos de ejemplo (B1, B7, B11).
- T3 `README.md` reescrito (148 líneas): resumen, problema, diagrama Mermaid, resultados a 03-12 (eval: extracción exacta 93/74/59 % en analítico y 100/100/82 % en grafo completo; CatBoost Brier 0,184), 11 decisiones técnicas enlazadas, stack corregido, inicio rápido con Groq, estructura actualizada (añade `ml/`, `evaluation/`, `evals/`, `docs/`), limitaciones, metodología, autor y licencia.
- T4 `LICENSE` (todos los derechos reservados, autor y UMA) y en `pyproject.toml` `license = "LicenseRef-Proprietary"` + `license-files = ["LICENSE"]` (PEP 639). Probado con `uv build` (uv 0.11) en un paquete de prueba: el wheel incluye `License-Expression` y el fichero.

## [2026-12-03 20:15] T5 verificación

- Script puntual: todas las rutas relativas enlazadas desde `README.md`, `docs/guia-desarrollo.md` y `docs/metodologia.md` existen.
- Comparación línea a línea con el README antiguo: todo lo que no está en el README nuevo está en la guía, salvo lo corregido a propósito (descripción antigua, «tiempo real», stack desactualizado, estructura antigua y la sección de metodología con `AGENTS.md`).
- No se ha tocado código Python. Pendiente que Ignacio ejecute `uv sync` y `uv run pytest -q` por el cambio de `pyproject.toml`.

## [2026-12-03 20:20] Cierre

B12 marcado en el documento de auditoría. Pendiente fuera de B12: actualizar la tabla de resultados del README tras la eval final; demo (GIF) e inglés cuando se decida; LinkedIn en «Autor».
