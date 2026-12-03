"""
scripts/build_airport_lookup.py
===============================
Genera `src/sgida/data/airports_iata.csv` (código IATA → ciudad en el
formato de la BD) para la normalización de entradas (evolutivo
B15-normalizar-entradas).

Fuente: el lookup oficial de BTS `L_AIRPORT` (la misma agencia que publica
el dataset de vuelos). Cada fila es, por ejemplo:

    "DFW","Dallas/Fort Worth, TX: Dallas/Fort Worth International"

La parte anterior a «:» es exactamente el `OriginCityName` del dataset.
Solo se conservan las ciudades que existen en la BD, así el CSV no
traduce a ciudades sin datos.

Uso (en el PC con la BD):

    uv run python scripts/build_airport_lookup.py
    uv run python scripts/build_airport_lookup.py --input L_AIRPORT.csv

Si la descarga falla, baja el CSV a mano desde
https://www.transtats.bts.gov/Download_Lookup.asp?Y11x72=Y_NVecbeg
y pásalo con --input.
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
import urllib.request
from pathlib import Path

from sgida.config.db import query
from sgida.tools.catalog import IATA_CSV_PATH

BTS_URL = "https://www.transtats.bts.gov/Download_Lookup.asp?Y11x72=Y_NVecbeg"


def decode_lookup(raw: bytes) -> str:
    """BTS sirve el CSV en UTF-8 o en Windows-1252 (p. ej. «Í» = 0xCD) según el fichero."""
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def parse_lookup(text: str) -> dict[str, str]:
    """`"DFW","Dallas/Fort Worth, TX: Dallas/…"` → {"DFW": "Dallas/Fort Worth, TX"}."""
    out: dict[str, str] = {}
    for row in csv.DictReader(io.StringIO(text)):
        code = (row.get("Code") or "").strip().upper()
        desc = (row.get("Description") or "").strip()
        if len(code) == 3 and ":" in desc:
            out[code] = desc.split(":", 1)[0].strip()
    return out


def filter_to_db(lookup: dict[str, str], cities: set[str]) -> dict[str, str]:
    return {code: city for code, city in lookup.items() if city in cities}


def write_csv(mapping: dict[str, str], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["iata", "city"])
        for code in sorted(mapping):
            writer.writerow([code, mapping[code]])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path, help="L_AIRPORT.csv ya descargado (si no, se descarga)")
    parser.add_argument("--output", type=Path, default=IATA_CSV_PATH)
    args = parser.parse_args()

    if args.input:
        text = decode_lookup(args.input.read_bytes())
    else:
        try:
            with urllib.request.urlopen(BTS_URL, timeout=60) as resp:  # noqa: S310 (URL fija)
                text = decode_lookup(resp.read())
        except OSError as exc:
            sys.exit(f"No se pudo descargar {BTS_URL}: {exc}\nDescárgalo a mano y usa --input.")

    lookup = parse_lookup(text)
    if not lookup:
        sys.exit("El fichero no tiene el formato esperado (columnas Code, Description).")

    rows = query("SELECT origin AS city FROM agg_route UNION SELECT destination FROM agg_route")
    cities = {r["city"] for r in rows}
    mapping = filter_to_db(lookup, cities)
    write_csv(mapping, args.output)

    covered = set(mapping.values())
    print(f"Lookup BTS: {len(lookup)} aeropuertos. En la BD: {len(mapping)} códigos "
          f"para {len(covered)} de {len(cities)} ciudades.")
    missing = sorted(cities - covered)
    if missing:
        print(f"Ciudades de la BD sin código IATA ({len(missing)}): {', '.join(missing[:20])}"
              + (" …" if len(missing) > 20 else ""))
    print(f"Escrito {args.output}")


if __name__ == "__main__":
    main()
