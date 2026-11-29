"""
src/sgida/ml/models.py
======================
Piezas que forman un modelo entrenado (evolutivo B7-comparacion-modelos-mlflow).

Cada familia de algoritmos entiende las features de forma distinta:
  - LightGBM: categóricas como tipo `category` de pandas (las trata de
    forma nativa).
  - CatBoost: categóricas como texto (también nativas).
  - RandomForest: todo numérico; las categóricas se convierten a un
    número por categoría (`OrdinalEncoder`, como el modelo anterior).
  - Regresión logística: solo numéricas, sin vacíos y en la misma
    escala; aerolínea y día de la semana en *one-hot* (una columna 0/1
    por valor). Las ciudades entran solo a través de sus tasas
    históricas (serían ~350 columnas cada una).

`Preprocessor` hace esa conversión y **guarda lo aprendido en
entrenamiento** (categorías conocidas, medianas, medias...), para
aplicar exactamente lo mismo en inferencia.

`TaskModel` = preprocesado + estimador (+ calibrador para el binario).
Estas clases se guardan dentro del artefacto (`joblib`), por eso viven
en el paquete de la aplicación y no en el de entrenamiento.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from sgida.ml.features import CATEGORICAL_FEATURES, NUMERIC_FEATURES, UNKNOWN

PREP_MODES = ("native_category", "catboost", "ordinal", "linear")
LINEAR_ONE_HOT = ["airline", "day_of_week"]


class Preprocessor:
    def __init__(self, mode: str) -> None:
        if mode not in PREP_MODES:
            raise ValueError(f"Modo de preprocesado desconocido: {mode}")
        self.mode = mode
        self.categories: dict[str, list[str]] = {}
        self.medians: dict[str, float] = {}
        self.means: dict[str, float] = {}
        self.stds: dict[str, float] = {}

    def fit(self, frame: pd.DataFrame) -> "Preprocessor":
        for col in CATEGORICAL_FEATURES:
            values = sorted(frame[col].astype(str).unique())
            if UNKNOWN not in values:
                values.append(UNKNOWN)
            self.categories[col] = values
        if self.mode == "linear":
            for col in NUMERIC_FEATURES:
                filled = frame[col].fillna(frame[col].median())
                self.medians[col] = float(frame[col].median())
                self.means[col] = float(filled.mean())
                self.stds[col] = float(filled.std()) or 1.0
        return self

    def _dtype(self, col: str) -> pd.CategoricalDtype:
        """Tipo categórico de la columna, creado una vez (crearlo en cada vuelo costaba ~0,5 ms)."""
        cache = self.__dict__.setdefault("_dtypes", {})
        if col not in cache:
            cache[col] = pd.CategoricalDtype(self.categories[col])
        return cache[col]

    def _known(self, frame: pd.DataFrame, col: str) -> pd.Series:
        """Categoría vista en entrenamiento, o UNKNOWN."""
        values = frame[col].astype(str)
        return values.where(values.isin(self.categories[col]), UNKNOWN)

    def transform(self, frame: pd.DataFrame) -> Any:
        if self.mode == "native_category":
            out = frame.copy()
            for col in CATEGORICAL_FEATURES:
                out[col] = pd.Series(self._known(frame, col), dtype=self._dtype(col), index=frame.index)
            return out
        if self.mode == "catboost":
            out = frame.copy()
            for col in CATEGORICAL_FEATURES:
                out[col] = self._known(frame, col)
            return out
        if self.mode == "ordinal":
            out = frame.copy()
            for col in CATEGORICAL_FEATURES:
                codes = {value: i for i, value in enumerate(self.categories[col])}
                out[col] = self._known(frame, col).map(codes).astype(float)
            return out.to_numpy(dtype=float)
        # linear
        columns = []
        for col in NUMERIC_FEATURES:
            raw = frame[col]
            columns.append(((raw.fillna(self.medians[col]) - self.means[col]) / self.stds[col]).to_numpy())
            columns.append(raw.isna().to_numpy(dtype=float))  # indicador de «desconocido»
        for col in LINEAR_ONE_HOT:
            known = self._known(frame, col)
            for value in self.categories[col]:
                columns.append((known == value).to_numpy(dtype=float))
        return np.column_stack(columns)


@dataclass
class TaskModel:
    """
    Un modelo para una tarea: preprocesado + estimador (+ calibrador).

    `output_index`: el RandomForest predice minutos de salida y llegada con
    un único estimador multi-salida (como el modelo anterior); cada
    TaskModel indica qué columna le corresponde.
    """

    preprocessor: Preprocessor
    estimator: Any
    calibrator: Any = None
    output_index: int | None = None
    # Argumentos extra al predecir (p. ej. CatBoost con un solo hilo, ver `use_single_thread`).
    predict_kwargs: dict[str, Any] | None = None

    # Los métodos aceptan `prepared`: la salida de `preprocessor.transform`
    # ya calculada. Los cuatro modelos de una familia comparten
    # preprocesado, así que en inferencia se hace una vez y no cuatro.

    def _input(self, frame: pd.DataFrame, prepared: Any) -> Any:
        return self.preprocessor.transform(frame) if prepared is None else prepared

    def predict(self, frame: pd.DataFrame, prepared: Any = None) -> np.ndarray:
        prediction = np.asarray(self.estimator.predict(self._input(frame, prepared), **(self.predict_kwargs or {})))
        if self.output_index is not None:
            prediction = prediction[:, self.output_index]
        return prediction.ravel() if prediction.ndim > 1 and prediction.shape[1] == 1 else prediction

    def predict_raw_proba(self, frame: pd.DataFrame, prepared: Any = None) -> np.ndarray:
        """Probabilidad de la clase positiva SIN calibrar (binario)."""
        return np.asarray(self.estimator.predict_proba(
            self._input(frame, prepared), **(self.predict_kwargs or {})))[:, 1]

    def predict_proba(self, frame: pd.DataFrame, prepared: Any = None) -> np.ndarray:
        """Probabilidad calibrada de la clase positiva (binario)."""
        raw = self.predict_raw_proba(frame, prepared)
        return self.calibrator.predict(raw) if self.calibrator is not None else raw

    def use_single_thread(self) -> None:
        """
        Predicción con un solo hilo. Para un único vuelo, repartir el trabajo
        entre todos los núcleos cuesta más que hacerlo (en Windows, ~10 veces
        más en RandomForest). Se aplica al publicar el modelo, después de
        evaluar en test (donde sí compensan varios hilos).
        """
        if type(self.estimator).__module__.startswith("catboost"):
            self.predict_kwargs = {"thread_count": 1}
        elif "n_jobs" in self.estimator.get_params():
            self.estimator.set_params(n_jobs=1)

    @property
    def classes_(self) -> list[str]:
        return [str(c) for c in self.estimator.classes_]
