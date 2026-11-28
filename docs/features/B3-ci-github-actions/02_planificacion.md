# Planificación: B3-ci-github-actions

## 1. Enfoque técnico
Primero se hace la suite **autónoma**: no necesita Ollama (fixture que simula su disponibilidad) ni el dataset completo (una muestra real pequeña que se convierte en una DuckDB temporal al arrancar los tests). Después se añade `ruff` y un workflow de GitHub Actions que, en cada push y *pull request*, instala dependencias, ejecuta `ruff check` y `pytest` con cobertura en Python 3.13.

## 2. Decisiones de diseño
| Decisión | Alternativas consideradas | Justificación |
|---|---|---|
| Fixture `autouse` que simula `ollama_available() → True` (P1-a) | `patch` test a test | Un solo sitio; respeta `requires_ollama` y los tests que simulan `False` |
| Muestra real en `tests/fixtures/flights_sample.parquet` (P2-b) | Saltar tests / datos sintéticos | Datos reales, ejecuta los tests de B1 en CI |
| La suite usa siempre la muestra (P3-b) | Solo en CI | Mismo resultado en cualquier máquina |
| `ruff` con reglas por defecto (P4-a) | + `ruff format` masivo | Errores reales sin reformatear todo el repo |
| Solo Python 3.13 + README actualizado (P5-a) | Matriz 3.11/3.13 | Tu entorno real; el README dejará de prometer 3.11 |
| `pytest-cov` sin umbral (P6-b) | Sin cobertura | Número real sin bloquear |
| Sin pre-commit (P7-b) | Hook local | CI es la única comprobación |
| `ruff` y `pytest-cov` en `backend/requirements.txt` | `requirements-dev.txt` separado | Ya están ahí `pytest` y `httpx`; la separación de dependencias de desarrollo llega con `pyproject.toml` en B5 |
| `ruff.toml` propio | `pyproject.toml` | Aún no hay `pyproject.toml` (B5); se migrará entonces |
| `OLLAMA_ENABLED=false` en el entorno de CI | Confiar solo en la fixture | Doble seguridad: ningún test puede llamar a la red por accidente |

## 3. Cambios por módulo

### `scripts/make_test_db.py` (nuevo)
Lee `data/Flight_Delay.parquet` con DuckDB y guarda en `tests/fixtures/flights_sample.parquet` solo las columnas que usan las tools y un subconjunto pensado para los tests:
- Todos los vuelos con origen `Chicago, IL` en **marzo de un año** (cubre `Chicago → Denver` a las 14:00 con `AA` y otras aerolíneas, alternativas con ≥10 vuelos y riesgo de cascada con >20).
- Los vuelos de las otras combinaciones que citan los tests (`New York → Los Angeles` en junio, `Denver → Chicago` en diciembre).
- Una muestra aleatoria fija (semilla) del resto, para que haya varios meses, horas, aerolíneas y las cinco causas.

Objetivo de tamaño: < 2 MB. El script se ejecuta una vez en tu PC; el Parquet resultante se sube a git.

### `tests/conftest.py`
- Fixture de sesión `autouse`: crea una DuckDB temporal (`tmp_path_factory`) con `CREATE TABLE flights AS SELECT * FROM 'flights_sample.parquet'` y apunta `Settings.DB_PATH` a ella durante toda la suite. Las tools leen `Settings.DB_PATH` en cada llamada, así que no hay que tocarlas.
- `db_available` pasa a comprobar esa BD temporal: los `requires_db` dejan de saltarse.
- Fixture `autouse`: `patch.object(Settings, "ollama_available", return_value=True)` salvo en tests con `@pytest.mark.requires_ollama`.

### `ruff.toml` (nuevo)
Reglas por defecto; excluye `venv/`, `frontend/`, `data/`, `docs/`. Se corrige lo que detecte en el código.

### `.github/workflows/ci.yml` (nuevo)
```yaml
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    env: { OLLAMA_ENABLED: "false" }
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.13", cache: pip }
      - run: pip install -r requirements.txt
      - run: ruff check .
      - run: pytest --cov=agents --cov=graph --cov=tools --cov=config --cov=backend --cov-report=term
```

### `backend/requirements.txt`
- Añadir `ruff` y `pytest-cov`.

### `README.md`
- Requisito `Python 3.13`.
- Insignia de CI arriba.
- Sección de tests: la suite usa la muestra, no necesita Ollama ni el dataset.

## 4. Contratos
Sin cambios en código de producción, salvo lo que obligue a corregir `ruff`.

## 5. Plan de pruebas
1. En tu PC con Ollama **apagado**: `pytest` completo en verde, sin tests saltados por falta de BD.
2. `ruff check .` sin errores.
3. Push de la rama → el workflow sale en verde en GitHub.

## 6. Despliegue
Al hacer push de la rama, GitHub detecta `.github/workflows/ci.yml` y lo ejecuta solo. Nada que configurar en GitHub.

## 7. Estimación de complejidad
- Nº aproximado de tareas: 9
- Mayor incertidumbre: que algún test con BD dependa de volúmenes que la muestra no tenga (se ajusta la muestra, no el test), y diferencias Windows/Linux que solo aparecerán en el primer run de CI.
