"""
tests/unit/test_ml_features.py
==============================
Features del modelo de retrasos (src/sgida/ml/features.py, evolutivo
B7-comparacion-modelos-mlflow).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from ml_synthetic import counts_from, synthetic_flights
from sgida.ml import features as f


@pytest.fixture(scope="module")
def train_flights():
    return synthetic_flights(4000, (2018, 2021), seed=1)


@pytest.fixture(scope="module")
def tables(train_flights):
    c = counts_from(train_flights, 15)
    return f.build_reference_tables(c["route"], c["airline"], c["origin_hour"], (2018, 2021))


class TestNormalization:
    def test_city_case_and_spaces(self):
        assert f.normalize_city("  Concord,   NC ") == f.normalize_city("CONCORD, NC") == "CONCORD, NC"

    def test_duplicated_spellings_are_merged(self):
        counts = pd.DataFrame({
            "origin": ["Concord, NC", "CONCORD, NC"], "destination": ["Denver, CO", "Denver, CO"],
            "n": [10, 30], "n_delayed": [5, 5], "sum_arr_delay": [100.0, 300.0], "sum_distance": [1000.0, 3000.0],
        })
        empty_airline = pd.DataFrame({"airline": ["AA"], "n": [40], "n_delayed": [10]})
        empty_oh = pd.DataFrame({"origin": ["Concord, NC"], "dep_hour": [8], "n": [40], "n_delayed": [10]})
        tables = f.build_reference_tables(counts, empty_airline, empty_oh, (2018, 2021))
        assert len(tables.route) == 1
        assert tables.route.loc[("CONCORD, NC", "DENVER, CO"), "distance"] == pytest.approx(100.0)


class TestReferenceTables:
    def test_smoothing_pulls_small_routes_to_global_rate(self):
        counts = pd.DataFrame({
            "origin": ["A", "B"], "destination": ["X", "X"],
            "n": [2, 100_000], "n_delayed": [2, 20_000],
            "sum_arr_delay": [100.0, 1_000_000.0], "sum_distance": [200.0, 1e7],
        })
        tables = f.build_reference_tables(
            counts, pd.DataFrame({"airline": ["AA"], "n": [1], "n_delayed": [0]}),
            pd.DataFrame({"origin": ["A"], "dep_hour": [8], "n": [1], "n_delayed": [0]}), (2018, 2021))
        small = tables.route.loc[("A", "X"), "delay_rate"]
        # 2 de 2 retrasados no da 100 %: se queda cerca de la tasa global (~20 %).
        assert small < 0.3
        assert tables.route.loc[("B", "X"), "delay_rate"] == pytest.approx(0.2, abs=1e-3)

    def test_knows_route_is_case_insensitive(self, tables):
        assert tables.knows_route("chicago, il", "DENVER, CO")
        assert not tables.knows_route("Nowhere, XX", "Denver, CO")


class TestCalendar:
    def test_day_of_week_and_holiday_distance(self):
        # 2023-07-04 (martes) es festivo; el 2 de julio faltan 2 días; el 6, pasaron 2.
        dates = pd.Series(pd.to_datetime(["2023-07-04", "2023-07-02", "2023-07-06"]))
        cal = f.calendar_features(dates)
        assert cal["day_of_week"].tolist() == ["1", "6", "3"]
        assert cal["days_to_holiday"].tolist() == [0, 2, -2]

    def test_far_from_holidays_is_clipped(self):
        cal = f.calendar_features(pd.Series(pd.to_datetime(["2023-03-15"])))
        assert abs(cal["days_to_holiday"].iloc[0]) == f.HOLIDAY_WINDOW_DAYS

    def test_unknown_date(self):
        cal = f.calendar_features(pd.Series([None, "no es fecha"]))
        assert cal["day_of_week"].tolist() == [f.UNKNOWN, f.UNKNOWN]
        assert cal["days_to_holiday"].isna().all()


class TestBuildFeatures:
    def test_columns_in_fixed_order(self, train_flights, tables):
        frame = f.build_features(train_flights.head(50), tables)
        assert list(frame.columns) == f.FEATURES
        assert len(frame) == 50

    def test_unknown_route_uses_global_rates(self, tables):
        flights = pd.DataFrame([{"airline": "ZZ", "origin": "Nowhere, XX", "destination": "Denver, CO",
                                 "month": 1, "dep_hour": 8, "flight_date": None}])
        row = f.build_features(flights, tables).iloc[0]
        assert row["route_delay_rate"] == pytest.approx(tables.global_delay_rate)
        assert row["airline_delay_rate"] == pytest.approx(tables.global_delay_rate)
        assert np.isnan(row["distance"])

    def test_flight_context_matches_training_rows(self, train_flights, tables):
        """Mismo vuelo por los dos caminos (entrenamiento e inferencia) → mismas features."""
        row = train_flights.iloc[0]
        context = {"airline": row["airline"], "origin": row["origin"], "destination": row["destination"],
                   "month": int(row["month"]), "scheduled_dep": int(row["dep_hour"]) * 100 + 30,
                   "flight_date": row["flight_date"].strftime("%Y-%m-%d")}
        from_training = f.build_features(train_flights.iloc[[0]], tables).reset_index(drop=True)
        from_context = f.build_features(f.flight_context_to_frame(context), tables)
        pd.testing.assert_frame_equal(from_training, from_context, check_dtype=False)

    def test_flight_context_requires_core_fields(self):
        assert f.flight_context_to_frame({"airline": "AA", "origin": "A", "destination": "B"}) is None


class TestFlightFeatures:
    """`flight_features` (API, un vuelo) debe dar lo mismo que `build_features` (entrenamiento)."""

    def _contexts(self, train_flights):
        rows = train_flights.sample(200, random_state=0)
        contexts = []
        for i, (_, row) in enumerate(rows.iterrows()):
            contexts.append({
                "airline": row["airline"] if i % 7 else "ZZ",                         # aerolínea desconocida
                "origin": row["origin"] if i % 11 else "Nowhere, XX",                 # aeropuerto desconocido
                "destination": row["destination"].lower() if i % 5 == 0 else row["destination"],
                "month": int(row["month"]),
                "scheduled_dep": int(row["dep_hour"]) * 100 + 15,
                "flight_date": None if i % 3 == 0 else row["flight_date"].strftime("%Y-%m-%d"),
            })
        contexts.append({**contexts[1], "flight_date": "2023-07-04"})  # festivo
        contexts.append({**contexts[1], "flight_date": "no es una fecha"})
        return contexts

    def test_same_features_as_training_path(self, train_flights, tables):
        for context in self._contexts(train_flights):
            expected = f.build_features(f.flight_context_to_frame(context), tables)
            actual = f.flight_features(context, tables)
            pd.testing.assert_frame_equal(actual, expected, check_dtype=False, obj=str(context))

    def test_requires_core_fields(self, tables):
        assert f.flight_features({"airline": "AA", "origin": "A", "destination": "B"}, tables) is None

    def test_lookups_are_not_saved_in_the_artifact(self, tables):
        import pickle

        tables.lookups()
        assert "_lookups" not in pickle.loads(pickle.dumps(tables)).__dict__
