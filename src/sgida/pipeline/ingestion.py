from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb

from sgida.config.settings import Settings

# ---------------------------------------------------------------------------
# Rutas y constantes
# ---------------------------------------------------------------------------

PARQUET_FILE_PATH = Path(Settings.PARQUET_PATH)
ANALYTICAL_DB_PATH = Path(Settings.DB_PATH)

TABLE_NAME = "flights"


# ---------------------------------------------------------------------------
# Validación
# ---------------------------------------------------------------------------

def validate_parquet(parquet_path: Path) -> None:
    """
    Comprueba que el archivo parquet existe y es legible.
    """

    if not parquet_path.exists():
        raise FileNotFoundError(
            f"No se encontró el archivo:\n{parquet_path}\n\n"
            "Descárgalo desde:\n"
            "https://www.kaggle.com/datasets/arvindnagaonkar/flight-delay"
        )

    try:
        with duckdb.connect() as con:
            con.execute(
                "SELECT * FROM read_parquet($path) LIMIT 1",
                {"path": str(parquet_path)},
            ).fetchone()

    except Exception as exc:
        raise ValueError(
            f"El archivo no parece ser un parquet válido:\n{exc}"
        ) from exc


# ---------------------------------------------------------------------------
# Esquema (evolutivo B4-datos-vista-agregados)
# ---------------------------------------------------------------------------
#
# `flights` es una VISTA sobre el Parquet: la .duckdb no copia los 30 M de
# filas. Las consultas generales de las tools leen tablas `agg_*` con una
# fila por grupo. Cada agregado guarda SUMAS y CONTEOS (no medias), para que
# la tool calcule `ROUND(suma / n, 2)` igual que antes calculaba
# `ROUND(AVG(...), 2)`. Cada agregado aplica el mismo WHERE que la consulta
# original a la que sustituye.
#
# Lo usan la ingesta real y `tests/conftest.py`, así que tests y producción
# tienen siempre el mismo esquema.

AGGREGATES = {
    # get_top_delay_airports
    "agg_airport": """
        SELECT
            OriginCityName                                          AS origin,
            SUM(DepDelayMinutes)                                    AS dep_delay_sum,
            COUNT(*)                                                AS n_flights,
            COUNT(*) FILTER (WHERE DepDelayMinutes > $threshold)    AS n_delayed
        FROM flights
        WHERE DepDelayMinutes IS NOT NULL
        GROUP BY OriginCityName
    """,
    # get_top_delay_airlines
    "agg_airline": """
        SELECT
            Marketing_Airline_Network                               AS airline,
            SUM(ArrDelayMinutes)                                    AS arr_delay_sum,
            COUNT(*)                                                AS n_flights,
            COUNT(*) FILTER (WHERE ArrDelayMinutes > $threshold)    AS n_delayed
        FROM flights
        WHERE ArrDelayMinutes IS NOT NULL
        GROUP BY Marketing_Airline_Network
    """,
    # get_top_delay_routes y routes_service (avg_distance ya no lo usa el modelo: B7 guarda la distancia en su artefacto).
    # Sin WHERE: cada función filtra lo suyo. COUNT(col) y SUM/AVG ignoran
    # los nulos, que es justo lo que hacía cada consulta original.
    "agg_route": """
        SELECT
            OriginCityName                                          AS origin,
            DestCityName                                            AS destination,
            SUM(ArrDelayMinutes)                                    AS arr_delay_sum,
            COUNT(ArrDelayMinutes)                                  AS n_arr,
            AVG(Distance)                                           AS avg_distance
        FROM flights
        GROUP BY OriginCityName, DestCityName
    """,
    # get_delay_by_month
    "agg_month": """
        SELECT
            Month                                                   AS month,
            SUM(ArrDelayMinutes)                                    AS arr_delay_sum,
            COUNT(*)                                                AS n_flights
        FROM flights
        WHERE ArrDelayMinutes IS NOT NULL
        GROUP BY Month
    """,
    # get_delay_by_hour
    "agg_hour": """
        SELECT
            (CRSDepTime // 100)                                     AS hour,
            SUM(DepDelayMinutes)                                    AS dep_delay_sum,
            COUNT(*)                                                AS n_flights
        FROM flights
        WHERE DepDelayMinutes IS NOT NULL
          AND CRSDepTime IS NOT NULL
          AND CRSDepTime BETWEEN 0 AND 2359
        GROUP BY hour
    """,
    # B23-filtros-tools-exploratorias: una fila por aerolínea, origen,
    # destino, mes y hora de salida programada. Las 6 tools exploratorias
    # suman sobre ella con filtros opcionales. `hour` es NULL si CRSDepTime
    # no es una hora válida (igual que agg_hour, que descarta esas filas).
    "agg_cube": """
        SELECT
            Marketing_Airline_Network                               AS airline,
            OriginCityName                                          AS origin,
            DestCityName                                            AS destination,
            Month                                                   AS month,
            CASE WHEN CRSDepTime BETWEEN 0 AND 2359
                 THEN CRSDepTime // 100 END                         AS hour,
            COUNT(*)                                                AS n_flights,
            SUM(DepDelayMinutes)                                    AS dep_delay_sum,
            COUNT(DepDelayMinutes)                                  AS n_dep,
            COUNT(*) FILTER (WHERE DepDelayMinutes > $threshold)    AS n_dep_delayed,
            SUM(ArrDelayMinutes)                                    AS arr_delay_sum,
            COUNT(ArrDelayMinutes)                                  AS n_arr,
            COUNT(*) FILTER (WHERE ArrDelayMinutes > $threshold)    AS n_arr_delayed,
            SUM(CarrierDelay)                                       AS carrier,
            SUM(WeatherDelay)                                       AS weather,
            SUM(NASDelay)                                           AS nas,
            SUM(SecurityDelay)                                      AS security,
            SUM(LateAircraftDelay)                                  AS late_aircraft
        FROM flights
        GROUP BY ALL
    """,
    # get_delay_causes_breakdown (una sola fila)
    "agg_causes": """
        SELECT
            SUM(CarrierDelay)       AS carrier,
            SUM(WeatherDelay)       AS weather,
            SUM(NASDelay)           AS nas,
            SUM(SecurityDelay)      AS security,
            SUM(LateAircraftDelay)  AS late_aircraft
        FROM flights
    """,
}


def build_schema(
    con: duckdb.DuckDBPyConnection,
    parquet_path: Path | str,
    threshold: int,
) -> None:
    """
    Crea en `con` la vista `flights` sobre `parquet_path`, las tablas
    `agg_*` y `schema_meta`. Borra antes lo que hubiera con esos nombres
    (también la tabla `flights` de una BD anterior a B4).

    `threshold` es el umbral de retraso (minutos) con el que se cuentan
    los vuelos retrasados de los agregados. Se guarda en `schema_meta`
    para que `src/sgida/config/db.py` avise si deja de coincidir con `Settings`.
    """
    # Ruta absoluta: DuckDB resuelve las relativas según el directorio de
    # trabajo de quien consulta, no según dónde está la .duckdb.
    parquet = str(Path(parquet_path).resolve())

    # Una vista no admite parámetros preparados: la ruta va como literal,
    # escapando comillas simples. Es una ruta local que decide el propio
    # proyecto, no un valor que venga del usuario o del LLM.
    literal = parquet.replace("'", "''")

    existing = dict(con.execute(
        "SELECT table_name, table_type FROM information_schema.tables "
        "WHERE table_schema = 'main'"
    ).fetchall())
    for name in ["schema_meta", *AGGREGATES, TABLE_NAME]:
        kind = existing.get(name)
        if kind == "VIEW":
            con.execute(f"DROP VIEW {name}")
        elif kind is not None:
            con.execute(f"DROP TABLE {name}")

    con.execute(
        f"CREATE VIEW {TABLE_NAME} AS SELECT * FROM read_parquet('{literal}')"
    )

    for name, sql in AGGREGATES.items():
        params = {"threshold": threshold} if "$threshold" in sql else {}
        con.execute(f"CREATE TABLE {name} AS {sql}", params)

    con.execute("CREATE TABLE schema_meta (key VARCHAR PRIMARY KEY, value VARCHAR)")
    con.executemany(
        "INSERT INTO schema_meta VALUES (?, ?)",
        [
            ("delay_threshold_minutes", str(threshold)),
            ("parquet_path", parquet),
            ("built_at", datetime.now(timezone.utc).isoformat(timespec="seconds")),
        ],
    )


# ---------------------------------------------------------------------------
# Creación de la base de datos
# ---------------------------------------------------------------------------

def setup_analytical_db(
    parquet_path: Path = PARQUET_FILE_PATH,
    db_path: Path = ANALYTICAL_DB_PATH,
) -> None:
    """
    Crea `analytical_db.duckdb` desde cero con `build_schema()`: vista
    `flights` sobre el Parquet + tablas agregadas. La BD ocupa pocos MB
    porque no copia el dataset.

    Si se mueve el proyecto de carpeta hay que volver a ejecutarla,
    porque la vista guarda la ruta absoluta del Parquet.
    """
    print(f"[setup_db] Validando parquet: {parquet_path}")
    validate_parquet(parquet_path)

    # Se empieza de cero: una BD anterior a B4 contiene la copia completa
    # (2,2 GB) y DuckDB no devuelve ese espacio al borrar la tabla.
    if db_path.exists():
        print(f"[setup_db] Eliminando base de datos anterior: {db_path}")
        db_path.unlink()

    print(f"[setup_db] Creando base de datos: {db_path}")

    with duckdb.connect(str(db_path)) as con:
        print("[setup_db] Creando vista y tablas agregadas...")
        build_schema(con, parquet_path, Settings.DELAY_THRESHOLD_MINUTES)

        result = con.execute(
            f"SELECT COUNT(*) FROM {TABLE_NAME}"
        ).fetchone()
        total_rows = result[0] if result else 0

        sizes = {
            name: con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
            for name in AGGREGATES
        }

    print()
    print("=" * 60)
    print("BASE DE DATOS INICIALIZADA")
    print("=" * 60)
    print(f"Archivo DB : {db_path} ({db_path.stat().st_size / 1e6:,.1f} MB)")
    print(f"Vista      : {TABLE_NAME} -> {parquet_path}")
    print(f"Registros  : {total_rows:,}")
    print(f"Umbral     : {Settings.DELAY_THRESHOLD_MINUTES} min")
    print()

    print("Tablas agregadas:")
    for name, rows in sizes.items():
        print(f"  - {name:<12} {rows:>8,} filas")

    print()
    print("[OK] DuckDB listo para consultas.")


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

def main() -> None:
    """Punto de entrada del comando `sgida-ingest`."""
    try:
        setup_analytical_db()

    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
