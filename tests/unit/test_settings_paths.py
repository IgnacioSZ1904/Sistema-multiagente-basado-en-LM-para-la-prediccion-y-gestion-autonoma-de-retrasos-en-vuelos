"""
tests/unit/test_settings_paths.py
=================================
Rutas de datos de `Settings` (evolutivo B5-empaquetado-pyproject).

Todas salen de DATA_DIR, y una ruta relativa se interpreta desde la raíz
del proyecto, así que los comandos funcionan desde cualquier carpeta.
`Settings` lee las variables de entorno al importarse, por eso los casos
con variables se comprueban en un proceso nuevo.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from sgida.config.settings import PROJECT_ROOT, Settings, _path

_PRINT_PATHS = (
    "import json; from sgida.config.settings import Settings as S; "
    "print(json.dumps({k: getattr(S, k) for k in "
    "['DATA_DIR', 'PARQUET_PATH', 'DB_PATH', 'DELAY_MODEL_PATH', 'NOTIFICATIONS_LOG_DIR', "
    "'APP_DB_PATH']}))"
)


_PATH_VARS = (
    "DATA_DIR", "PARQUET_PATH", "DB_PATH", "DELAY_MODEL_PATH", "NOTIFICATIONS_LOG_DIR", "APP_DB_PATH",
)


def _paths_in_subprocess(cwd: Path, **env: str) -> dict[str, str]:
    # Las variables de ruta se pasan vacías ("" = sin definir para _path) para
    # que no las rellene el .env de la raíz: python-dotenv no sobrescribe una
    # variable que ya existe.
    blank = dict.fromkeys(_PATH_VARS, "")
    out = subprocess.run(
        [sys.executable, "-c", _PRINT_PATHS],
        cwd=cwd, env={**os.environ, **blank, **env}, capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_project_root_contains_pyproject():
    assert (PROJECT_ROOT / "pyproject.toml").is_file()


def test_relative_path_is_resolved_from_project_root(monkeypatch):
    monkeypatch.setenv("X_TEST_PATH", "data/x.duckdb")
    assert Path(_path("X_TEST_PATH", Path("unused"))) == PROJECT_ROOT / "data" / "x.duckdb"


def test_absolute_path_is_kept(monkeypatch, tmp_path):
    monkeypatch.setenv("X_TEST_PATH", str(tmp_path / "x.duckdb"))
    assert Path(_path("X_TEST_PATH", Path("unused"))) == tmp_path / "x.duckdb"


def test_default_paths_live_under_data_dir():
    data = Path(Settings.DATA_DIR)
    for name in ("PARQUET_PATH", "NOTIFICATIONS_LOG_DIR"):
        assert Path(getattr(Settings, name)).is_relative_to(data), name


def test_data_dir_env_moves_every_path(tmp_path):
    paths = _paths_in_subprocess(tmp_path, DATA_DIR=str(tmp_path / "datos"))
    for name, value in paths.items():
        if name == "DELAY_MODEL_PATH":
            continue  # B7: el modelo publicado vive en models/, versionado, no en DATA_DIR
        assert Path(value).is_relative_to(tmp_path / "datos"), name


def test_published_model_lives_in_repo_models_folder(tmp_path):
    # En un proceso nuevo: la suite cambia DELAY_MODEL_PATH (conftest) para no usar el modelo real.
    paths = _paths_in_subprocess(tmp_path)
    assert Path(paths["DELAY_MODEL_PATH"]) == PROJECT_ROOT / "models" / "delay_model.joblib"


def test_defaults_do_not_depend_on_working_directory(tmp_path):
    """Ejecutar desde otra carpeta no cambia dónde se buscan los datos."""
    paths = _paths_in_subprocess(tmp_path)
    assert Path(paths["DB_PATH"]).is_relative_to(PROJECT_ROOT)
