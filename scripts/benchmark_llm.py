"""
scripts/benchmark_llm.py
========================
Compara modelos locales de Ollama con consultas completas de SGIDA
(evolutivo B14-qwen-local-cpu). Se ejecuta en el PC con Ollama y la base
de datos; tarda de 20 a 40 minutos con los tres modelos por defecto.

    ollama pull qwen3:1.7b
    ollama pull qwen3:4b
    ollama pull qwen3:8b
    uv run python scripts/benchmark_llm.py
    uv run python scripts/benchmark_llm.py --models qwen3:1.7b --runs 2

Escribe la tabla en docs/benchmark_llm.md y la imprime por pantalla.
"""

from __future__ import annotations

import argparse
import platform
from datetime import datetime
from pathlib import Path

from sgida.config.llm import ollama_num_thread
from sgida.config.settings import Settings
from sgida.evaluation.llm_benchmark import (
    DEFAULT_QUERIES,
    markdown_table,
    run_query_measured,
    summarize,
    warm_up,
)

OUTPUT = Path(__file__).resolve().parents[1] / "docs" / "benchmark_llm.md"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models", default="qwen3:1.7b,qwen3:4b,qwen3:8b")
    parser.add_argument("--queries", default=",".join(DEFAULT_QUERIES), help="disrupcion,general")
    parser.add_argument("--runs", type=int, default=1, help="repeticiones de cada consulta")
    args = parser.parse_args()

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    queries = [q.strip() for q in args.queries.split(",") if q.strip()]
    rows = []
    loads = {}
    for model in models:
        print(f"\n=== {model} ===")
        try:
            loads[model] = warm_up(model)
            print(f"  cargado en {loads[model]:.1f} s")
        except Exception as exc:
            print(f"  no se pudo cargar ({type(exc).__name__}: {exc}). ¿Hiciste `ollama pull {model}`?")
            continue
        for name in queries:
            for run in range(1, args.runs + 1):
                print(f"  {name} (ejecución {run}/{args.runs})…", flush=True)
                row = summarize(run_query_measured(model, name, DEFAULT_QUERIES[name]))
                rows.append(row)
                print(f"    {'OK' if row['ok'] else 'FALLO'} en {row['wall_s']} s · "
                      f"generación {row['output_tok_s']} tok/s · {row['note']}")

    report = (
        f"# Benchmark de modelos locales (Ollama)\n\n"
        f"Generado el {datetime.now():%Y-%m-%d %H:%M} con `scripts/benchmark_llm.py`.\n\n"
        f"- CPU: {platform.processor() or platform.machine()} · hilos usados: {ollama_num_thread()}\n"
        f"- `OLLAMA_NUM_CTX={Settings.OLLAMA_NUM_CTX}` · `OLLAMA_REASONING={Settings.OLLAMA_REASONING}` · "
        f"`LLM_MAX_TOKENS={Settings.LLM_MAX_TOKENS}`\n"
        f"- Carga inicial (s): " + ", ".join(f"{m} {s:.1f}" for m, s in loads.items()) + "\n\n"
        + markdown_table(rows)
        + "\nLectura = velocidad leyendo el prompt; generación = velocidad escribiendo la respuesta.\n"
    )
    OUTPUT.write_text(report, encoding="utf-8")
    print("\n" + report)
    print(f"Guardado en {OUTPUT}")


if __name__ == "__main__":
    main()
