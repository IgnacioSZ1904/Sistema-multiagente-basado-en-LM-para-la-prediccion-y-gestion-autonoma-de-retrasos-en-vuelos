"""
src/sgida/pipeline/training/families.py
=======================================
Familias de modelos del banco de comparación (evolutivo
B7-comparacion-modelos-mlflow).

Cada familia entrena, con los mismos datos, hasta cuatro tareas:
  - disruption: P(retraso en llegada > umbral), calibrada (binario)
  - arr_delay, dep_delay: minutos de retraso (regresión)
  - cause: causa dominante (multiclase)

| Familia        | Tareas            | Publicable |
|----------------|-------------------|------------|
| heuristic      | las 4             | no (ya es el respaldo en producción) |
| logistic       | solo disruption   | no (le faltan minutos y causa)       |
| random_forest  | las 4             | sí |
| lightgbm       | las 4             | sí |
| catboost       | las 4             | sí |

Parada temprana: LightGBM y CatBoost añaden árboles mientras mejoren en
la mitad A de la validación (2022) y paran tras `EARLY_STOPPING_ROUNDS`
sin mejora. Así no hay que adivinar cuántos árboles poner (P6-a).

Calibración: un modelo puede ordenar bien los vuelos (los retrasados
reciben más probabilidad) y aun así dar números desajustados (dice 40 %
a vuelos que se retrasan el 25 % de las veces). La regresión isotónica
aprende, en la mitad B de la validación, una función creciente que
corrige esos números. Se aplica a todas las familias para que la
comparación sea justa.
"""

from __future__ import annotations

import time
import warnings
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression

from sgida.ml.features import CATEGORICAL_FEATURES, normalize_airline, normalize_city
from sgida.ml.models import Preprocessor, TaskModel
from sgida.pipeline.training.data import CAUSE_COLUMNS, RANDOM_STATE, UNKNOWN_CAUSE, dominant_cause

FAMILIES = ["heuristic", "logistic", "random_forest", "lightgbm", "catboost"]
PUBLISHABLE = {"random_forest", "lightgbm", "catboost"}
TASKS = ["disruption", "arr_delay", "dep_delay", "cause"]

EARLY_STOPPING_ROUNDS = 50

# Hiperparámetros razonables (P6-a). random_forest = configuración del
# modelo anterior (150 árboles, profundidad 20) más `min_samples_leaf=50`:
# sin ese mínimo cada hoja guarda 1-2 vuelos y el bosque crece con los
# datos (571 MB con 50.000 vuelos; con 1M serían varios GB de RAM).
DEFAULT_PARAMS: dict[str, dict[str, Any]] = {
    "logistic": {"C": 1.0, "max_iter": 1000},
    "random_forest": {"n_estimators": 150, "max_depth": 20, "min_samples_leaf": 50},
    "lightgbm": {"n_estimators": 2000, "learning_rate": 0.05, "num_leaves": 63, "min_child_samples": 100},
    "catboost": {"iterations": 1000, "learning_rate": 0.1, "depth": 8},
}


@dataclass
class TrainingData:
    """Una partición: vuelos originales (con etiquetas) y su matriz de features."""

    raw: pd.DataFrame
    X: pd.DataFrame

    @property
    def delayed(self) -> np.ndarray:
        return self.raw["delayed"].to_numpy()

    @property
    def cause(self) -> np.ndarray:
        return self.raw["cause"].to_numpy()

    def minutes(self, task: str) -> np.ndarray:
        return self.raw["arr_delay" if task == "arr_delay" else "dep_delay"].to_numpy(dtype=float)


@dataclass
class FamilyResult:
    name: str
    params: dict[str, Any]
    train_seconds: float
    models: dict[str, TaskModel] = field(default_factory=dict)
    heuristic: "HeuristicBaseline | None" = None
    best_iterations: dict[str, int] = field(default_factory=dict)

    @property
    def publishable(self) -> bool:
        return self.name in PUBLISHABLE and all(task in self.models for task in TASKS)

    def has(self, task: str) -> bool:
        return self.heuristic is not None or task in self.models

    def proba(self, data: TrainingData, calibrated: bool = True) -> np.ndarray:
        if self.heuristic is not None:
            return self.heuristic.proba(data.raw)
        model = self.models["disruption"]
        return model.predict_proba(data.X) if calibrated else model.predict_raw_proba(data.X)

    def minutes(self, task: str, data: TrainingData) -> np.ndarray:
        if self.heuristic is not None:
            return self.heuristic.minutes(task, data.raw)
        return np.maximum(0.0, self.models[task].predict(data.X))

    def cause(self, data: TrainingData) -> np.ndarray:
        if self.heuristic is not None:
            return self.heuristic.cause(data.raw)
        return np.asarray(self.models["cause"].predict(data.X)).astype(str).ravel()


# ---------------------------------------------------------------------------
# Heurístico (referencia)
# ---------------------------------------------------------------------------

class HeuristicBaseline:
    """
    Equivalente offline del heurístico SQL de producción: para cada
    combinación exacta (aerolínea, origen, destino, mes, hora), la media
    de train. Combinación sin vuelos en train → valores globales.
    """

    KEYS = ["airline", "origin", "destination", "month", "dep_hour"]

    def fit(self, train: pd.DataFrame) -> "HeuristicBaseline":
        frame = self._keyed(train)
        grouped = frame.groupby(self.KEYS)
        self.table = grouped.agg(
            rate=("delayed", "mean"), arr=("arr_delay", "mean"), dep=("dep_delay", "mean"),
            **{c: (c, "mean") for c in [*CAUSE_COLUMNS, "security_delay"]},
        )
        self.table["cause"] = dominant_cause(self.table)
        self.global_rate = float(frame["delayed"].mean())
        self.global_arr = float(frame["arr_delay"].mean())
        self.global_dep = float(frame["dep_delay"].mean())
        return self

    def _keyed(self, frame: pd.DataFrame) -> pd.DataFrame:
        return frame.assign(
            airline=frame["airline"].map(normalize_airline),
            origin=frame["origin"].map(normalize_city),
            destination=frame["destination"].map(normalize_city),
        )

    def _lookup(self, frame: pd.DataFrame) -> pd.DataFrame:
        keyed = self._keyed(frame)
        return self.table.reindex(pd.MultiIndex.from_frame(keyed[self.KEYS]))

    def proba(self, frame: pd.DataFrame) -> np.ndarray:
        return self._lookup(frame)["rate"].fillna(self.global_rate).to_numpy()

    def minutes(self, task: str, frame: pd.DataFrame) -> np.ndarray:
        column, default = ("arr", self.global_arr) if task == "arr_delay" else ("dep", self.global_dep)
        return self._lookup(frame)[column].fillna(default).to_numpy()

    def cause(self, frame: pd.DataFrame) -> np.ndarray:
        return self._lookup(frame)["cause"].fillna(UNKNOWN_CAUSE).astype(str).to_numpy()


# ---------------------------------------------------------------------------
# Entrenamiento por familia
# ---------------------------------------------------------------------------

def _calibrate(model: TaskModel, calibration: TrainingData) -> TaskModel:
    calibrator = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
    calibrator.fit(model.predict_raw_proba(calibration.X), calibration.delayed)
    model.calibrator = calibrator
    return model


def _train_logistic(params, train, early, calibration, result: FamilyResult) -> None:
    prep = Preprocessor("linear").fit(train.X)
    estimator = LogisticRegression(C=params["C"], max_iter=params["max_iter"])
    estimator.fit(prep.transform(train.X), train.delayed)
    result.models["disruption"] = _calibrate(TaskModel(prep, estimator), calibration)


def _train_random_forest(params, train, early, calibration, result: FamilyResult) -> None:
    from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor

    prep = Preprocessor("ordinal").fit(train.X)
    X = prep.transform(train.X)
    common = {**params, "random_state": RANDOM_STATE, "n_jobs": -1}

    binary = RandomForestClassifier(**common).fit(X, train.delayed)
    result.models["disruption"] = _calibrate(TaskModel(prep, binary), calibration)

    # Un único regresor multi-salida (salida, llegada), como el modelo anterior.
    minutes = np.column_stack([train.minutes("dep_delay"), train.minutes("arr_delay")])
    regressor = RandomForestRegressor(**common).fit(X, minutes)
    result.models["dep_delay"] = TaskModel(prep, regressor, output_index=0)
    result.models["arr_delay"] = TaskModel(prep, regressor, output_index=1)

    cause = RandomForestClassifier(**common, class_weight="balanced").fit(X, train.cause)
    result.models["cause"] = TaskModel(prep, cause)


def _train_lightgbm(params, train, early, calibration, result: FamilyResult) -> None:
    import lightgbm as lgb

    # LightGBM 4.7 marca `eval_set` como obsoleto en favor de `eval_X`/`eval_y`,
    # pero con estos últimos el clasificador no convierte etiquetas de texto
    # (falla con la causa "weather"). Se usa `eval_set` (versión fijada < 5)
    # y se silencia solo ese aviso.
    warnings.filterwarnings("ignore", message="The argument 'eval_set' is deprecated")

    prep = Preprocessor("native_category").fit(train.X)
    X, X_early = prep.transform(train.X), prep.transform(early.X)
    common = {**params, "random_state": RANDOM_STATE, "n_jobs": -1, "verbose": -1}
    stop = [lgb.early_stopping(EARLY_STOPPING_ROUNDS, verbose=False)]

    binary = lgb.LGBMClassifier(**common).fit(
        X, train.delayed, eval_set=[(X_early, early.delayed)], callbacks=stop)
    result.models["disruption"] = _calibrate(TaskModel(prep, binary), calibration)
    result.best_iterations["disruption"] = int(binary.best_iteration_ or params["n_estimators"])

    for task in ("arr_delay", "dep_delay"):
        regressor = lgb.LGBMRegressor(**common).fit(
            X, train.minutes(task), eval_set=[(X_early, early.minutes(task))], callbacks=stop)
        result.models[task] = TaskModel(prep, regressor)
        result.best_iterations[task] = int(regressor.best_iteration_ or params["n_estimators"])

    cause = lgb.LGBMClassifier(**common, class_weight="balanced").fit(
        X, train.cause, eval_set=[(X_early, early.cause)], callbacks=stop)
    result.models["cause"] = TaskModel(prep, cause)
    result.best_iterations["cause"] = int(cause.best_iteration_ or params["n_estimators"])


def _train_catboost(params, train, early, calibration, result: FamilyResult) -> None:
    from catboost import CatBoostClassifier, CatBoostRegressor

    prep = Preprocessor("catboost").fit(train.X)
    X, X_early = prep.transform(train.X), prep.transform(early.X)
    common = {**params, "random_seed": RANDOM_STATE, "thread_count": -1, "verbose": 0,
              "allow_writing_files": False, "cat_features": CATEGORICAL_FEATURES,
              "early_stopping_rounds": EARLY_STOPPING_ROUNDS}

    binary = CatBoostClassifier(**common).fit(X, train.delayed, eval_set=(X_early, early.delayed))
    result.models["disruption"] = _calibrate(TaskModel(prep, binary), calibration)
    result.best_iterations["disruption"] = int(binary.get_best_iteration() or 0)

    for task in ("arr_delay", "dep_delay"):
        regressor = CatBoostRegressor(**common).fit(
            X, train.minutes(task), eval_set=(X_early, early.minutes(task)))
        result.models[task] = TaskModel(prep, regressor)
        result.best_iterations[task] = int(regressor.get_best_iteration() or 0)

    cause = CatBoostClassifier(**common, loss_function="MultiClass", auto_class_weights="Balanced").fit(
        X, train.cause, eval_set=(X_early, early.cause))
    result.models["cause"] = TaskModel(prep, cause)
    result.best_iterations["cause"] = int(cause.get_best_iteration() or 0)


_TRAINERS = {
    "logistic": _train_logistic,
    "random_forest": _train_random_forest,
    "lightgbm": _train_lightgbm,
    "catboost": _train_catboost,
}


def train_family(
    name: str,
    train: TrainingData,
    early: TrainingData,
    calibration: TrainingData,
    params: dict[str, Any] | None = None,
) -> FamilyResult:
    """Entrena todas las tareas de una familia y mide cuánto tarda."""
    if name not in FAMILIES:
        raise ValueError(f"Familia desconocida: {name}")
    start = time.perf_counter()
    if name == "heuristic":
        result = FamilyResult(name, {}, 0.0, heuristic=HeuristicBaseline().fit(train.raw))
    else:
        used = {**DEFAULT_PARAMS[name], **(params or {})}
        result = FamilyResult(name, used, 0.0)
        _TRAINERS[name](used, train, early, calibration, result)
    result.train_seconds = time.perf_counter() - start
    return result
