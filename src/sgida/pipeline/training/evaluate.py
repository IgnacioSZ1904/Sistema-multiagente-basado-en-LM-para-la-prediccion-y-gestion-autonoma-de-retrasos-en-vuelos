"""
src/sgida/pipeline/training/evaluate.py
=======================================
Métricas, coste del modelo y elección del ganador (evolutivo
B7-comparacion-modelos-mlflow).

Métricas del binario (probabilidad de retraso > umbral):
  - Brier: media de (p − real)². 0 es perfecto; predecir siempre la tasa
    base (~0,24) da ≈ 0,18. Mide a la vez acierto y calibración. PRINCIPAL (P7-a).
  - Log loss: como Brier, pero castiga mucho estar muy seguro y fallar.
  - ROC-AUC: probabilidad de que un vuelo retrasado reciba más
    probabilidad que uno puntual (0,5 = azar).
  - PR-AUC (average precision): calidad al buscar los retrasados; más
    informativa que ROC-AUC con clases desequilibradas.
  - Precisión / recall con el umbral de disrupción: de los marcados como
    disrupción, cuántos lo eran; y de las disrupciones, cuántas se marcan.
"""

from __future__ import annotations

import io
import statistics
import time
from typing import Any

import joblib
import numpy as np
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    f1_score,
    log_loss,
    mean_absolute_error,
    precision_score,
    recall_score,
    roc_auc_score,
    root_mean_squared_error,
)

MAX_ARTIFACT_MB = 100.0
MAX_LATENCY_MS = 50.0


def binary_metrics(y_true: np.ndarray, probability: np.ndarray, threshold: float) -> dict[str, float]:
    probability = np.clip(probability, 1e-6, 1 - 1e-6)
    predicted = probability >= threshold
    return {
        "brier": float(brier_score_loss(y_true, probability)),
        "log_loss": float(log_loss(y_true, probability)),
        "roc_auc": float(roc_auc_score(y_true, probability)),
        "pr_auc": float(average_precision_score(y_true, probability)),
        "precision": float(precision_score(y_true, predicted, zero_division=0)),
        "recall": float(recall_score(y_true, predicted, zero_division=0)),
        "predicted_positive_rate": float(predicted.mean()),
    }


def regression_metrics(y_true: np.ndarray, predicted: np.ndarray) -> dict[str, float]:
    return {
        "mae": float(mean_absolute_error(y_true, predicted)),
        "rmse": float(root_mean_squared_error(y_true, predicted)),
    }


def cause_metrics(y_true: np.ndarray, predicted: np.ndarray) -> dict[str, float]:
    return {
        "accuracy": float(accuracy_score(y_true, predicted)),
        "f1_macro": float(f1_score(y_true, predicted, average="macro", zero_division=0)),
    }


def serialized_size_mb(obj: Any) -> float:
    """Tamaño que ocupará en disco (mismo formato que el artefacto)."""
    buffer = io.BytesIO()
    joblib.dump(obj, buffer)
    return buffer.getbuffer().nbytes / 1_000_000


def median_latency_ms(predict_once, repeats: int = 30) -> float:
    """Mediana de lo que tarda una predicción completa de un vuelo (features + modelos)."""
    predict_once()  # la primera llamada calienta cachés
    timings = []
    for _ in range(repeats):
        start = time.perf_counter()
        predict_once()
        timings.append((time.perf_counter() - start) * 1000)
    return statistics.median(timings)


def select_family(
    summary: dict[str, dict[str, Any]],
    max_mb: float = MAX_ARTIFACT_MB,
    max_ms: float = MAX_LATENCY_MS,
) -> tuple[str | None, dict[str, str]]:
    """
    Regla de elección (P7-a): entre las familias publicables, la de menor
    Brier en test que cumpla los límites de tamaño y latencia. Devuelve
    la ganadora (o None) y el motivo de cada decisión.
    """
    reasons: dict[str, str] = {}
    candidates = []
    for name, info in summary.items():
        if not info.get("publishable"):
            reasons[name] = "no publicable (referencia de comparación)"
        elif info["size_mb"] > max_mb:
            reasons[name] = f"descartada: {info['size_mb']:.1f} MB > {max_mb:.0f} MB"
        elif info["latency_ms"] > max_ms:
            reasons[name] = f"descartada: {info['latency_ms']:.1f} ms > {max_ms:.0f} ms"
        else:
            candidates.append(name)
            reasons[name] = "candidata"
    if not candidates:
        return None, reasons
    winner = min(candidates, key=lambda name: summary[name]["metrics"]["disruption.brier"])
    reasons[winner] = "elegida: menor Brier entre las candidatas"
    return winner, reasons


def calibration_plot(curves: dict[str, tuple[np.ndarray, np.ndarray]], path) -> None:
    """Curva de calibración: probabilidad predicha frente a frecuencia real, por familia."""
    import matplotlib

    matplotlib.use("Agg")  # sin ventana: solo fichero
    import matplotlib.pyplot as plt
    from sklearn.calibration import calibration_curve

    fig, ax = plt.subplots(figsize=(6, 6))
    ax.plot([0, 1], [0, 1], linestyle="--", color="grey", label="Calibración perfecta")
    for name, (y_true, probability) in curves.items():
        real, predicted = calibration_curve(y_true, probability, n_bins=10, strategy="quantile")
        ax.plot(predicted, real, marker="o", label=name)
    ax.set_xlabel("Probabilidad predicha de retraso > umbral")
    ax.set_ylabel("Frecuencia real de retraso")
    ax.set_title("Calibración en test (2023)")
    ax.legend(loc="upper left")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
