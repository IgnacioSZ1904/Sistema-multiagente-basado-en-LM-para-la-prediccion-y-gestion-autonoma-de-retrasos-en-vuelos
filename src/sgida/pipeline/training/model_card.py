"""
src/sgida/pipeline/training/model_card.py
=========================================
Genera la model card (P9-a) a partir de la plantilla
`model_card_template.md` y de los resultados del entrenamiento.
Las secciones de texto (uso previsto, límites) se editan en la plantilla;
las tablas y cifras las rellena este módulo en cada entrenamiento.
"""

from __future__ import annotations

from pathlib import Path
from string import Template
from typing import Any

TEMPLATE_PATH = Path(__file__).with_name("model_card_template.md")

FAMILY_LABELS = {
    "heuristic": "Heurístico (actual)",
    "logistic": "Regresión logística",
    "random_forest": "Random Forest",
    "lightgbm": "LightGBM",
    "catboost": "CatBoost",
}


def _fmt(value: Any, digits: int = 3) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def comparison_table(summary: dict[str, dict[str, Any]]) -> str:
    header = (
        "| Familia | Brier | Brier sin calibrar | Brier sin fecha | ROC-AUC | PR-AUC | "
        "MAE llegada | MAE salida | F1 causa | Tamaño (MB) | Latencia (ms) | Entreno (s) |\n"
        "|---|---|---|---|---|---|---|---|---|---|---|---|"
    )
    rows = []
    for name, info in summary.items():
        m = info["metrics"]
        rows.append(
            f"| {FAMILY_LABELS.get(name, name)} | {_fmt(m.get('disruption.brier'), 4)} "
            f"| {_fmt(m.get('disruption.brier_uncalibrated'), 4)} | {_fmt(m.get('disruption.brier_no_date'), 4)} "
            f"| {_fmt(m.get('disruption.roc_auc'))} | {_fmt(m.get('disruption.pr_auc'))} "
            f"| {_fmt(m.get('arr_delay.mae'), 2)} | {_fmt(m.get('dep_delay.mae'), 2)} "
            f"| {_fmt(m.get('cause.f1_macro'))} | {_fmt(info.get('size_mb'), 1)} "
            f"| {_fmt(info.get('latency_ms'), 1)} | {_fmt(info.get('train_seconds'), 0)} |"
        )
    return "\n".join([header, *rows])


def selection_table(reasons: dict[str, str]) -> str:
    rows = [f"| {FAMILY_LABELS.get(name, name)} | {reason} |" for name, reason in reasons.items()]
    return "\n".join(["| Familia | Decisión |", "|---|---|", *rows])


def render(context: dict[str, Any]) -> str:
    return Template(TEMPLATE_PATH.read_text(encoding="utf-8")).substitute(context)
