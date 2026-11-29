"""
tests/unit/test_predictor.py
============================
Inferencia del modelo de retrasos (src/sgida/ml/predictor.py, evolutivo
B7-comparacion-modelos-mlflow) con modelos simulados: carga, formato y
cómo se construye la `DelayPrediction`.
"""

from __future__ import annotations

import joblib
import numpy as np
import pytest

from ml_synthetic import counts_from, synthetic_flights
from sgida.config.settings import Settings
from sgida.ml.features import build_reference_tables
from sgida.ml.predictor import FORMAT_VERSION, DelayPredictor

CONTEXT = {"airline": "AA", "origin": "Chicago, IL", "destination": "Denver, CO",
           "month": 3, "scheduled_dep": 1400}


class _Fixed:
    """Modelo simulado: devuelve siempre lo mismo."""

    class _Identity:
        def transform(self, frame):
            return frame

    preprocessor = _Identity()

    def __init__(self, value):
        self.value = value

    def predict(self, frame, prepared=None):
        return np.array([self.value])

    def predict_proba(self, frame, prepared=None):
        return np.array([self.value])


def _artifact(probability=0.7, arr=40.0, dep=35.0, cause="weather", version=FORMAT_VERSION):
    flights = synthetic_flights(500, (2018, 2021), seed=1)
    c = counts_from(flights, 15)
    return {
        "format_version": version,
        "family": "simulada",
        "tables": build_reference_tables(c["route"], c["airline"], c["origin_hour"], (2018, 2021)),
        "models": {"disruption": _Fixed(probability), "arr_delay": _Fixed(arr),
                   "dep_delay": _Fixed(dep), "cause": _Fixed(cause)},
    }


class TestPredict:
    def test_builds_delay_prediction(self):
        prediction = DelayPredictor(_artifact(0.7)).predict(CONTEXT)
        assert prediction == {
            "expected_dep_delay_min": 35.0, "expected_arr_delay_min": 40.0,
            "is_disruption": True, "confidence": 0.7, "main_cause": "weather",
            "disruption_probability": 0.7,
        }

    @pytest.mark.parametrize("probability, expected", [(0.49, False), (0.5, True)])
    def test_disruption_uses_probability_threshold(self, probability, expected, monkeypatch):
        monkeypatch.setattr(Settings, "DISRUPTION_PROBABILITY_THRESHOLD", 0.5)
        assert DelayPredictor(_artifact(probability)).predict(CONTEXT)["is_disruption"] is expected

    def test_confidence_is_certainty_either_way(self):
        assert DelayPredictor(_artifact(0.1)).predict(CONTEXT)["confidence"] == 0.9

    def test_probability_is_never_absolute(self):
        assert DelayPredictor(_artifact(1.0)).predict(CONTEXT)["disruption_probability"] == 0.99
        assert DelayPredictor(_artifact(0.0)).predict(CONTEXT)["disruption_probability"] == 0.01

    def test_negative_minutes_are_clipped(self):
        prediction = DelayPredictor(_artifact(arr=-4.0, dep=-2.0)).predict(CONTEXT)
        assert prediction["expected_arr_delay_min"] == 0.0
        assert prediction["expected_dep_delay_min"] == 0.0

    def test_unknown_route_returns_none(self):
        assert DelayPredictor(_artifact()).predict({**CONTEXT, "origin": "Nowhere, XX"}) is None

    def test_missing_field_returns_none(self):
        assert DelayPredictor(_artifact()).predict({**CONTEXT, "airline": None}) is None


class TestLoad:
    def test_missing_file(self, tmp_path):
        assert DelayPredictor.load(tmp_path / "no.joblib") is None

    def test_broken_file(self, tmp_path):
        path = tmp_path / "roto.joblib"
        path.write_text("no es un joblib")
        assert DelayPredictor.load(path) is None

    def test_old_format_is_rejected(self, tmp_path):
        """El artefacto de prediccion-ml-real (sin format_version) no se usa: se cae al heurístico."""
        path = tmp_path / "viejo.joblib"
        joblib.dump({"regressor": None, "classifier": None}, path)
        assert DelayPredictor.load(path) is None

    def test_valid_artifact(self, tmp_path):
        path = tmp_path / "m.joblib"
        joblib.dump(_artifact(), path)
        assert DelayPredictor.load(path).family == "simulada"
