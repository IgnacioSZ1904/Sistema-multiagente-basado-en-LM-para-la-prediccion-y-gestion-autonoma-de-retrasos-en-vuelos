"""
src/sgida/ml/predictor.py
=========================
Uso del modelo de retrasos en tiempo de ejecución (evolutivo
B7-comparacion-modelos-mlflow).

Carga el artefacto que genera `sgida-train` (`models/delay_model.joblib`)
y convierte un `FlightContext` en una `DelayPrediction`:

  - `disruption_probability`: probabilidad calibrada de llegar con más de
    `DELAY_THRESHOLD_MINUTES` de retraso.
  - `is_disruption`: esa probabilidad ≥ `DISRUPTION_PROBABILITY_THRESHOLD`.
  - `confidence`: max(p, 1 − p). Un 0,5 es «no lo sé»; 0,95, muy seguro
    en un sentido u otro.
  - Minutos esperados (salida y llegada) y causa dominante: modelos
    propios del mismo artefacto (la severidad del agente de disrupciones
    necesita los minutos).

Seguridad: `joblib.load` ejecuta código al deserializar. Solo se carga el
artefacto del propio repositorio o el que indique la configuración.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib
import numpy as np

from sgida.config.logging_config import get_logger
from sgida.config.settings import Settings
from sgida.graph.state import DelayPrediction
from sgida.ml.features import flight_features

logger = get_logger("ml.predictor")

FORMAT_VERSION = 2
PROBABILITY_FLOOR = 0.01


class DelayPredictor:
    def __init__(self, artifact: dict[str, Any]) -> None:
        self.artifact = artifact
        self.tables = artifact["tables"]
        self.models = artifact["models"]

    @property
    def family(self) -> str:
        return self.artifact["family"]

    @classmethod
    def load(cls, path: str | Path) -> "DelayPredictor | None":
        """None (sin lanzar) si no existe, no se puede leer o es de otro formato."""
        path = Path(path)
        if not path.exists():
            logger.warning("Modelo de retrasos no encontrado en %s; se usará el heurístico SQL.", path)
            return None
        try:
            artifact = joblib.load(path)
        except Exception as exc:  # noqa: BLE001
            logger.error("No se pudo cargar el modelo de retrasos (%s): %s", path, exc)
            return None
        if not isinstance(artifact, dict) or artifact.get("format_version") != FORMAT_VERSION:
            logger.error(
                "El modelo de %s tiene un formato antiguo o desconocido; reentrena con `sgida-train`.", path
            )
            return None
        logger.info(
            "Modelo de retrasos cargado: %s, entrenado %s", artifact.get("family"), artifact.get("trained_at")
        )
        return cls(artifact)

    def predict(self, flight_context: dict[str, Any]) -> DelayPrediction | None:
        """
        None si faltan datos del vuelo o la ruta no aparece en los años de
        entrenamiento (sin historial, la predicción no sería fiable; el
        agente usa entonces el heurístico).
        """
        features = flight_features(flight_context, self.tables)
        if features is None:
            return None
        if not self.tables.knows_route(flight_context["origin"], flight_context["destination"]):
            logger.info("Ruta sin historial en el modelo: %s -> %s", flight_context["origin"],
                        flight_context["destination"])
            return None

        try:
            # Preprocesado una sola vez por objeto `Preprocessor` (los modelos
            # de una familia comparten el mismo).
            prepared: dict[int, Any] = {}

            def inputs(task: str) -> Any:
                preprocessor = self.models[task].preprocessor
                if id(preprocessor) not in prepared:
                    prepared[id(preprocessor)] = preprocessor.transform(features)
                return prepared[id(preprocessor)]

            # Recorte a [0,01; 0,99]: la calibración isotónica puede dar 0 o 1
            # exactos en zonas con pocos datos, y nadie puede estar seguro al
            # 100 % de que un vuelo futuro se retrasará (o no).
            probability = float(np.clip(self.models["disruption"].predict_proba(features, inputs("disruption"))[0],
                                        PROBABILITY_FLOOR, 1 - PROBABILITY_FLOOR))
            arr_delay = float(self.models["arr_delay"].predict(features, inputs("arr_delay"))[0])
            dep_delay = float(self.models["dep_delay"].predict(features, inputs("dep_delay"))[0])
            cause = str(self.models["cause"].predict(features, inputs("cause"))[0])
        except Exception as exc:  # noqa: BLE001
            logger.error("Error en la inferencia del modelo de retrasos: %s", exc)
            return None

        return DelayPrediction(
            expected_dep_delay_min=round(max(0.0, dep_delay), 1),
            expected_arr_delay_min=round(max(0.0, arr_delay), 1),
            is_disruption=probability >= Settings.DISRUPTION_PROBABILITY_THRESHOLD,
            confidence=round(max(probability, 1.0 - probability), 2),
            main_cause=cause,
            disruption_probability=round(probability, 3),
        )
