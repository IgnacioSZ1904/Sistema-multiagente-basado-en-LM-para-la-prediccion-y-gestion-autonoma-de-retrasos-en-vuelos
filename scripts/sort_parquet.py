"""
scripts/sort_parquet.py
=======================
Reescribe `data/Flight_Delay.parquet` ordenado por ciudad de origen, mes
y ciudad de destino (evolutivo B4-datos-vista-agregados).

Por qué: desde B4, `flights` es una vista sobre el Parquet. Un Parquet se
guarda en bloques (row groups) y cada bloque lleva el mínimo y el máximo
de cada columna. Si el fichero está ordenado por fecha, cada bloque
contiene todas las ciudades y una consulta como "Chicago en marzo" tiene
que leerlos todos. Ordenado por origen y mes, los vuelos de Chicago en
marzo quedan juntos en pocos bloques y DuckDB se salta el resto mirando
solo esas estadísticas.

Seguridad: escribe primero en un fichero temporal, comprueba que tiene
las mismas filas y los mismos totales que el original y solo entonces lo
sustituye. El original se puede volver a descargar de Kaggle.

    venv\\Scripts\\python scripts\\sort_parquet.py

Tras ejecutarlo no hace falta reconstruir la BD: la vista apunta a la
misma ruta.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "Flight_Delay.parquet"
TARGET = SOURCE.with_name("Flight_Delay.sorted.tmp.parquet")

SORT_KEYS = "OriginCityName, Month, DestCityName"

# Comprobación de integridad: mismas filas y mismos totales
CHECK = """
    SELECT COUNT(*), SUM(DepDelayMinutes), SUM(ArrDelayMinutes),
           COUNT(DISTINCT OriginCityName), SUM(Distance)
    FROM read_parquet($path)
"""


def main() -> None:
    if not SOURCE.exists():
        sys.exit(f"No existe {SOURCE}")

    with duckdb.connect() as con:
        # Ordenar 30 M de filas no cabe en memoria en un portátil: DuckDB
        # usa disco temporal y un límite de memoria para no saturar el PC.
        con.execute("SET memory_limit = '4GB'")
        con.execute("SET temp_directory = $dir", {"dir": tempfile.gettempdir()})
        con.execute("SET preserve_insertion_order = true")

        print(f"Ordenando {SOURCE.name} por {SORT_KEYS}...")
        start = time.perf_counter()
        con.execute(
            f"COPY (SELECT * FROM read_parquet($src) ORDER BY {SORT_KEYS}) "
            "TO $dst (FORMAT parquet, COMPRESSION zstd)",
            {"src": str(SOURCE), "dst": str(TARGET)},
        )
        print(f"Escrito en {time.perf_counter() - start:,.0f} s")

        before = con.execute(CHECK, {"path": str(SOURCE)}).fetchone()
        after = con.execute(CHECK, {"path": str(TARGET)}).fetchone()

    if before[0] != after[0] or before[3] != after[3] or any(
        abs((a or 0) - (b or 0)) > 1e-6 * max(1.0, abs(a or 0))
        for a, b in zip(before[1:], after[1:])
    ):
        TARGET.unlink(missing_ok=True)
        sys.exit(f"Los totales no coinciden, no se sustituye nada.\n{before}\n{after}")

    size_before = SOURCE.stat().st_size
    os.replace(TARGET, SOURCE)
    print(f"Filas: {after[0]:,} (iguales). Totales: iguales.")
    print(f"Tamaño: {size_before / 1e6:,.0f} MB -> {SOURCE.stat().st_size / 1e6:,.0f} MB")
    print("[OK] Parquet ordenado.")


if __name__ == "__main__":
    main()
