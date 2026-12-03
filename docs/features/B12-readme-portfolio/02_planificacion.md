# Planificación: B12-readme-portfolio

## 1. Enfoque

Separar los dos lectores (ver análisis). `README.md` pasa a ser la **portada**: qué es, cómo funciona, qué tal funciona y cómo arrancarlo. Todo lo operativo se **mueve sin perder nada** a `docs/guia-desarrollo.md`. La metodología pasa a `docs/metodologia.md`. Solo documentación: no se toca código.

## 2. Decisiones de diseño

| # | Decisión | Por qué |
|---|---|---|
| D1 | `docs/metodologia.md` describe lo que hacemos de verdad, no la plantilla de `CLAUDE.md` | La plantilla incluye fases que no aplicamos (lecciones, HTML de revisión); publicarla sería inexacto (1B) |
| D2 | README solo en español | Decisión 2A; el inglés se puede añadir después sin rehacer nada |
| D3 | Diagrama Mermaid `flowchart` | Lo dibuja GitHub y es texto versionable (4A) |
| D4 | Tabla de resultados con fecha (03-12-2026) y enlace a cada informe | Cifras reales hoy; quedan marcadas para actualizar tras la eval final (6A) |
| D5 | Tabla «decisiones técnicas»: decisión → por qué → evolutivo | Es lo que se pregunta en una entrevista; cada fila enlaza a su `docs/features/B*` como prueba |
| D6 | Inicio rápido solo con Groq | Es el camino de minutos; Ollama, reentrenar y eval van a la guía |
| D7 | Sin GIF ni capturas | Decisión 5C; queda el hueco previsto en la estructura para añadirlo después |
| D8 | Todos los derechos reservados | Propiedad intelectual compartida con la UMA; para licenciar hace falta el acuerdo de ambos titulares |

## 3. Cambios por fichero

### `README.md` (reescrito, objetivo ~150 líneas)

1. Título, badge de CI y una frase que resume el proyecto.
2. **Qué es**: el problema (efecto dominó de los retrasos) y la solución en un párrafo. Origen: TFG, Universidad de Málaga.
3. **Arquitectura**: diagrama Mermaid (supervisor híbrido → analítico, disrupción, comunicación; con DuckDB, modelo CatBoost y LLM Groq/Ollama) y una línea por agente.
4. **Resultados** (a fecha 03-12-2026):
   - LLM (`docs/evaluacion.md`): gpt-oss-120b 93 % de extracción exacta (50 consultas) y 100 % en el grafo completo (20); p50 ~2 s con Groq frente a ~90 s con qwen3:1.7b en CPU.
   - Modelo ML (`docs/model_card.md`): CatBoost, Brier 0,184 (heurístico 0,236), ROC-AUC 0,62, 10,5 ms por vuelo; elegido entre 5 familias con MLflow.
   - Datos: 30 M de vuelos (2018-2023); consultas agregadas en milisegundos (B4).
5. **Decisiones técnicas destacadas** (tabla, ~10 filas): supervisor híbrido (B11), SQL parametrizado (B1), agregados DuckDB (B4/B23), comparación de modelos con MLflow (B7), eval set del LLM (B10), proveedor configurable y Qwen en CPU (B13/B14), normalización de entradas (B15), reducción de tokens (B16), streaming SSE e historial (B6), CI (B3), frontend TypeScript con tipos generados del OpenAPI (B9).
6. **Stack** (corregido: React + TypeScript + Vite, CatBoost, MLflow, uv, ruff, Vitest).
7. **Inicio rápido**: requisitos, `uv sync`, `.env`, ordenar Parquet + ingesta, `uvicorn`, `npm run dev`. Enlace a la guía para todo lo demás.
8. **Estructura del repositorio** (añadiendo `evals/`, `src/sgida/evaluation/`, `docs/`).
9. **Limitaciones**: datos históricos 2018-2023 sin feed en vivo (corrige «tiempo real»), solo vuelos nacionales de EE. UU., notificaciones simuladas, Ollama en CPU lento, eval de 53+3 consultas, el modelo mejora la tasa base solo un 3 % en Brier.
10. **Metodología**: dos líneas y enlace a `docs/metodologia.md`.
11. **Autor y licencia**: nombre, TFG UMA, LinkedIn (si me lo pasas) y aviso de licencia.

### `docs/guia-desarrollo.md` (nuevo)

Lo que sale del README, casi literal: requisitos completos (Groq y Ollama), ajuste de Ollama en CPU, detalles de datos e ingesta (incluida `agg_cube` de B23), reentrenar el modelo, API y endpoints, CLI, tests, lint y CI, eval set (`sgida-eval` y sus opciones), normalización de entradas y ahorro de tokens.

### `docs/metodologia.md` (nuevo, ~50 líneas)

Ciclo: `01_analisis` (problema, opciones con pros y contras, recomendación) → decisión humana punto por punto → `02_planificacion` → `03_tareas_pendientes` → implementación con tests y `ruff` → `99_devlog` → cierre en el documento de auditoría. Reglas: ninguna fase avanza sin aprobación; la calidad del LLM se mide aparte con el eval set; nombres `B<n>-<nombre>`. Ejemplos enlazados: B1, B7 y B11. Cómo se usa la IA: asistente que analiza y propone; las decisiones y los commits son del autor.

### `LICENSE` (nuevo): todos los derechos reservados

Aviso de copyright (Ignacio Segovia y Universidad de Málaga, 2026): el código se publica solo para consulta y evaluación; cualquier uso, copia o modificación requiere permiso. Se podrá abrir más adelante si la UMA lo aprueba.

`pyproject.toml`: `license = "LicenseRef-Proprietary"` y `license-files = ["LICENSE"]` (formato estándar PEP 639 para una licencia no abierta), comprobando que `uv sync` lo acepta.

### Sin cambios

`CLAUDE.md` (sigue local e ignorado) y `frontend/README.md` (revisado: está al día).

## 4. Plan de pruebas

Revisión manual (9B):
- Yo compruebo con un script puntual que todos los enlaces relativos del README y de los dos docs nuevos existen (no queda en el repo).
- Compruebo que todo bloque de la guía antigua está en el README o en `docs/guia-desarrollo.md`.
- `uv run pytest` y `ruff` no cambian (no se toca código), salvo que `pyproject.toml` rompa algo: lo ejecuto.
- Tú revisas el README renderizado en GitHub tras el push (sobre todo el diagrama Mermaid).

## 5. Pendiente fuera de B12

- Actualizar la tabla de resultados tras la eval final (se apunta en las tareas de esa tanda).
- Demo (GIF o capturas) e inglés, cuando decidas.
