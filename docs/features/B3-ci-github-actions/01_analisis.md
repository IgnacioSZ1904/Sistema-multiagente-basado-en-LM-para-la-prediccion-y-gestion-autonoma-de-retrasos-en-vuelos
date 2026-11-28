# Análisis: B3-ci-github-actions

## 1. Petición original
> B3 (D7-A) del backlog: "CI con GitHub Actions: ruff + pytest + mini base de datos de prueba + pre-commit. Incluye simular `Settings.ollama_available()` en los tests de integración de agentes."

## 2. Objetivo
Que cada `git push` y cada *pull request* a GitHub ejecuten automáticamente el linter y los tests, y muestren un check verde o rojo. Para que eso tenga sentido, la suite tiene que pasar **sin Ollama y sin el dataset de 772 MB**, que no existen en los servidores de GitHub.

## 3. Estado actual del proyecto

### 3.1 Qué es CI y qué aporta
*Continuous Integration*: un servidor limpio (de GitHub, gratis para repos públicos) descarga tu código, instala dependencias y ejecuta las comprobaciones en cada cambio. Aporta tres cosas:
1. Detecta lo que "funciona en mi máquina" pero no en otra (rutas de Windows, dependencias no declaradas, ficheros no subidos).
2. Impide que un cambio rompa algo sin que te enteres.
3. Es una señal visible en el repo (insignia del README) que los reclutadores reconocen.

### 3.2 Lo que hay
| Pieza | Estado |
|---|---|
| Repositorio remoto | `github.com/IgnacioSZ1904/Sistema-multiagente-...` (rama `main`) |
| Tests | 238 en `tests/` (unit + integration), `pytest.ini` con marcadores `requires_db` y `requires_ollama` |
| Base de datos en tests | Los `requires_db` se **saltan** si no existe `data/analytical_db.duckdb` → en CI se saltarían ~50 tests, incluidos los de seguridad SQL de B1 |
| Ollama en tests | El LLM se simula con `patch(...get_llm)`, pero **`Settings.ollama_available()` hace una petición HTTP real** a `localhost:11434`. Sin Ollama, los agentes entran en modo degradado → 8 tests fallan |
| Test inestable | `test_supervisor.py::test_iteration_limit_forces_early_termination_before_disruption_agent` falla solo en la suite completa; previsiblemente misma causa |
| Linter / formato | Ninguno |
| Workflow de GitHub Actions | No existe (`.github/` no existe) |

### 3.3 El problema de Ollama, en detalle
```python
# agents/disruption_agent.py
if not Settings.ollama_available() and not state.get("error"):
    return <modo degradado>          # nunca llega a llamar al LLM simulado
```
El test simula `get_llm`, pero el agente pregunta antes "¿está Ollama encendido?" a la red real. Un test unitario o de integración no debe depender de servicios externos: su resultado tiene que ser el mismo en cualquier máquina. Ya hay tests que simulan esa comprobación a `False` a propósito (`test_disruption_agent.py:269`); falta lo contrario por defecto.

## 4. Alcance
### Dentro de alcance
- Aislar los tests de Ollama.
- Base de datos mínima de prueba para que los `requires_db` se ejecuten en CI.
- `ruff` (linter) con su configuración y corregir lo que detecte.
- Workflow `.github/workflows/ci.yml`.
- `pre-commit` con ruff.
- Insignia de CI en el README.

### Fuera de alcance
- Fijar versiones de dependencias / `pyproject.toml` → B5 (en CI instalaremos `requirements.txt` tal cual).
- Tests del frontend → B9.
- Docker → B8.
- Evaluación del LLM → B10.

## 5. Riesgos y dependencias
| Riesgo | Probabilidad | Impacto | Mitigación |
|---|---|---|---|
| Tests que pasan en Windows y fallan en Linux (rutas, mayúsculas) | Media | Medio | Es justo lo que CI debe detectar; se corrigen en este evolutivo |
| Algún test de BD espera volúmenes reales (p. ej. rutas con >100 vuelos) | Alta | Medio | La muestra se construye para cumplir esos umbrales (ver P2) |
| Ruff detecta muchos avisos en código antiguo | Media | Bajo | Reglas por defecto (errores reales, no estilo) y corrección en commit separado |
| Dependencias sin versión fijada cambien y rompan CI | Media | Medio | Se acepta hasta B5; si ocurre, se fija solo esa dependencia |

## 6. Preguntas abiertas (decisiones tuyas)
- [ ] **P1. Aislar Ollama.** (a) Fixture `autouse` en `tests/conftest.py` que simula `ollama_available() → True` en todos los tests, salvo los marcados `requires_ollama`; los tests que quieran `False` ya lo simulan explícitamente y su `patch` tiene prioridad. (b) Añadir el `patch` test a test. *Recomiendo (a)*: un solo sitio y nadie lo olvida en tests futuros.
- [ ] **P2. Base de datos de prueba.** (a) Seguir saltando los `requires_db` en CI. (b) **Muestra real**: un script `scripts/make_test_db.py` extrae del dataset unos pocos miles de vuelos de varias rutas (suficientes para los umbrales de los tests) a `tests/fixtures/flights_sample.parquet` (pocos cientos de KB, se sube a git); `conftest.py` crea con ella una DuckDB temporal cuando no existe la real. (c) Datos sintéticos generados en el test. *Recomiendo (b)*: datos reales, CI ejecuta los tests de seguridad SQL y el dataset BTS es de dominio público.
- [ ] **P3. ¿Qué tests usan la muestra?** (a) Solo en CI, cuando no hay BD real (en tu PC siguen usando la real). (b) Siempre la muestra, también en tu PC: tests más rápidos y deterministas. *Recomiendo (b)*: un test no debería cambiar de resultado según qué datos tengas en local; la BD real queda para pruebas manuales.
- [ ] **P4. Ruff.** (a) Reglas por defecto (errores reales: imports sin usar, variables no definidas...). (b) Además `ruff format` sobre todo el repo (cambia el formato de casi todos los ficheros). *Recomiendo (a)* ahora; el formateo masivo, si lo quieres, en un commit aparte para no mezclarlo con cambios reales.
- [ ] **P5. Versiones de Python en CI.** (a) Solo 3.13 (la de tu `venv`). (b) 3.11 y 3.13 (el README dice "3.11+"). *Recomiendo (b)*: comprueba lo que promete el README a coste casi nulo.
- [ ] **P6. Cobertura.** (a) Sin cobertura. (b) `pytest-cov` mostrando el % en el log de CI, sin umbral mínimo. *Recomiendo (b)*: da un número real para el README sin bloquear nada.
- [ ] **P7. pre-commit.** (a) Hook local que ejecuta ruff antes de cada commit. (b) Sin pre-commit, solo CI. *Recomiendo (a)*: el error salta en tu PC antes de subirlo. Requiere ejecutar una vez `pre-commit install`.

## 7. Criterios de aceptación
- [ ] `pytest` pasa en verde sin Ollama encendido y sin `data/analytical_db.duckdb`.
- [ ] Los tests `requires_db` (incluidos los de B1) se ejecutan en CI, no se saltan.
- [ ] `ruff check .` sin errores.
- [ ] El workflow se ejecuta en GitHub al hacer push y sale en verde.
- [ ] Insignia de CI en el README.
