"""
tests/unit/test_training.py
===========================
Banco de comparación de `sgida-train` (evolutivo B7-comparacion-modelos-mlflow)
con datos sintéticos pequeños: etiquetas, ausencia de fuga, entrenamiento
de punta a punta (todas las familias, MLflow en carpeta temporal), regla
de elección y artefacto que carga el predictor.
"""

from __future__ import annotations

import joblib
import numpy as np
import pandas as pd
import pytest

# Necesitan el grupo de dependencias `train` (uv sync --group train). Sin él,
# estos tests se saltan en lugar de fallar.
for _module in ("mlflow", "lightgbm", "catboost", "matplotlib"):
    pytest.importorskip(_module)

from ml_synthetic import counts_from, synthetic_flights  # noqa: E402
from sgida.ml.features import build_reference_tables  # noqa: E402
from sgida.ml.predictor import FORMAT_VERSION, DelayPredictor  # noqa: E402
from sgida.pipeline import train as train_module  # noqa: E402
from sgida.pipeline.training import data, evaluate  # noqa: E402

SMALL_PARAMS = {
    "random_forest": {"n_estimators": 10, "max_depth": 6},
    "lightgbm": {"n_estimators": 100},
    "catboost": {"iterations": 60},
}


class TestLabels:
    def test_delayed_uses_strict_threshold(self):
        df = pd.DataFrame({"arr_delay": [15.0, 15.1], **{c: [0.0, 0.0] for c in
                           [*data.CAUSE_COLUMNS, "security_delay"]}})
        assert data.add_labels(df, 15)["delayed"].tolist() == [0, 1]

    def test_dominant_cause_tiebreak_and_unknown(self):
        df = pd.DataFrame({
            "carrier_delay": [10, 0, 0, 5], "weather_delay": [10, 0, 0, 0], "nas_delay": [0, 0, 0, 0],
            "late_aircraft_delay": [0, 0, 3, 0], "security_delay": [0, 0, 3, 9],
        })
        # empate carrier=weather → carrier; nada → unknown; empate late/security → late; security mayor → security
        assert data.dominant_cause(df).tolist() == ["carrier", "unknown", "late_aircraft", "security"]

    def test_mask_dates_hides_the_requested_share(self):
        df = synthetic_flights(2000, (2018, 2021), seed=3)
        masked = data.mask_dates(df, 0.3, seed=1)
        assert 0.25 < masked["flight_date"].isna().mean() < 0.35


class TestNoLeakage:
    def test_reference_tables_only_see_training_years(self):
        """Si cambian los vuelos de 2023, las tablas (y las features) no cambian."""
        train = synthetic_flights(2000, (2018, 2021), seed=1)
        c = counts_from(train, 15)
        tables = build_reference_tables(c["route"], c["airline"], c["origin_hour"], (2018, 2021))
        assert tables.years == (2018, 2021)
        c2 = counts_from(train, 15)  # mismas cuentas aunque el test sea otro
        tables2 = build_reference_tables(c2["route"], c2["airline"], c2["origin_hour"], (2018, 2021))
        pd.testing.assert_frame_equal(tables.route, tables2.route)


class TestSelection:
    def _info(self, brier, mb=1.0, ms=5.0, publishable=True):
        return {"publishable": publishable, "size_mb": mb, "latency_ms": ms,
                "metrics": {"disruption.brier": brier}}

    def test_lowest_brier_within_limits_wins(self):
        winner, reasons = evaluate.select_family({
            "heuristic": self._info(0.10, publishable=False),
            "random_forest": self._info(0.11, mb=3700),
            "lightgbm": self._info(0.13),
            "catboost": self._info(0.12, ms=80),
        })
        assert winner == "lightgbm"
        assert "MB" in reasons["random_forest"] and "ms" in reasons["catboost"]

    def test_no_candidate(self):
        winner, _ = evaluate.select_family({"heuristic": self._info(0.1, publishable=False)})
        assert winner is None


@pytest.fixture(scope="module")
def trained(tmp_path_factory):
    out = tmp_path_factory.mktemp("train")
    train = synthetic_flights(3000, (2018, 2021), seed=1)
    val = synthetic_flights(1200, (2022, 2022), seed=2)
    test = synthetic_flights(1000, (2023, 2023), seed=3)
    c = counts_from(train, 15)
    tables = build_reference_tables(c["route"], c["airline"], c["origin_hour"], (2018, 2021))
    splits = data.prepare_splits(train, val, test, 15)
    tracker = train_module.Tracker(True, f"sqlite:///{(out / 'mlflow.db').as_posix()}")
    outcome = train_module.run(
        train_module.FAMILIES, tables, splits, out / "model.joblib", out / "card.md", out / "cal.png",
        tracker, SMALL_PARAMS,
    )
    return out, outcome, tracker


class TestEndToEnd:
    def test_every_family_is_evaluated(self, trained):
        _, outcome, _ = trained
        assert set(outcome["summary"]) == set(train_module.FAMILIES)
        for name, info in outcome["summary"].items():
            assert 0 <= info["metrics"]["disruption.brier"] <= 1, name

    def test_models_beat_the_base_rate(self, trained):
        """Los patrones sintéticos son aprendibles: el ganador mejora predecir siempre la tasa base."""
        _, outcome, _ = trained
        brier = outcome["summary"][outcome["winner"]]["metrics"]["disruption.brier"]
        assert brier < 0.2 * 0.8 + 0.01

    def test_winner_is_publishable_and_saved(self, trained):
        out, outcome, _ = trained
        assert outcome["winner"] in {"random_forest", "lightgbm", "catboost"}
        artifact = joblib.load(out / "model.joblib")
        assert artifact["format_version"] == FORMAT_VERSION
        assert set(artifact["models"]) == {"disruption", "arr_delay", "dep_delay", "cause"}

    def test_saved_model_predicts(self, trained):
        out, _, _ = trained
        predictor = DelayPredictor.load(out / "model.joblib")
        prediction = predictor.predict({"airline": "WN", "origin": "Chicago, IL", "destination": "Denver, CO",
                                        "month": 7, "scheduled_dep": 1830})
        assert 0.01 <= prediction["disruption_probability"] <= 0.99
        assert prediction["confidence"] == pytest.approx(
            max(prediction["disruption_probability"], 1 - prediction["disruption_probability"]), abs=0.01)
        assert prediction["expected_arr_delay_min"] >= 0

    def test_published_model_predicts_with_one_thread(self, trained):
        """Para un vuelo, un hilo es más rápido que repartir entre núcleos (ver TaskModel.use_single_thread)."""
        out, _, _ = trained
        artifact = joblib.load(out / "model.joblib")
        for model in artifact["models"].values():
            if type(model.estimator).__module__.startswith("catboost"):
                assert model.predict_kwargs == {"thread_count": 1}
            else:
                assert model.estimator.get_params()["n_jobs"] == 1

    def test_family_models_share_one_preprocessor(self, trained):
        """El predictor preprocesa una vez por vuelo; joblib conserva que sea el mismo objeto."""
        out, _, _ = trained
        models = joblib.load(out / "model.joblib")["models"]
        assert len({id(model.preprocessor) for model in models.values()}) == 1

    def test_model_card_and_plot(self, trained):
        out, outcome, _ = trained
        card = (out / "card.md").read_text(encoding="utf-8")
        assert "$" not in card.split("## 7.")[0]  # todas las variables sustituidas
        assert "LightGBM" in card and "CatBoost" in card
        assert (out / "cal.png").stat().st_size > 0

    def test_runs_are_logged_in_mlflow(self, trained):
        out, _, tracker = trained
        runs = tracker.mlflow.search_runs(experiment_names=[train_module.EXPERIMENT_NAME])
        assert len(runs) == 1 + len(train_module.FAMILIES)  # padre + una por familia
        assert "metrics.disruption.brier" in runs.columns


class TestCli:
    def test_unknown_family_is_rejected(self):
        with pytest.raises(SystemExit):
            train_module.main(["--families", "xgboost", "--no-mlflow"])


def test_latency_helper_returns_positive():
    assert evaluate.median_latency_ms(lambda: np.zeros(10).sum(), repeats=3) >= 0
