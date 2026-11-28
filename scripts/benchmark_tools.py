"""
scripts/benchmark_tools.py
==========================
Mide la latencia de cada tool contra la base de datos real
(evolutivo B4-datos-vista-agregados).

Ejecuta cada llamada N veces y muestra la mediana en milisegundos.
La primera ejecución de cada tool se descarta (calentamiento) para no
medir solo cachés frías.

    venv\\Scripts\\python scripts/benchmark_tools.py
"""

from __future__ import annotations

import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.analytical_agent import _lookup_route_distance  # noqa: E402
from backend.app.services import routes_service  # noqa: E402
from tools.analytical_tools import (  # noqa: E402
    get_cascade_risk_context,
    get_delay_by_hour,
    get_delay_by_month,
    get_delay_causes_breakdown,
    get_flight_historical_stats,
    get_top_delay_airlines,
    get_top_delay_airports,
    get_top_delay_routes,
)
from tools.disruption_tools import (  # noqa: E402
    estimate_affected_passengers,
    find_alternative_flights,
    get_airport_ground_activity,
)

RUNS = 5
FLIGHT = {"airline": "AA", "origin": "Chicago, IL", "destination": "Denver, CO", "month": 3}

CASES = [
    ("get_top_delay_airports", lambda: get_top_delay_airports.invoke({"limit": 10})),
    ("get_top_delay_airlines", lambda: get_top_delay_airlines.invoke({"limit": 10})),
    ("get_top_delay_routes", lambda: get_top_delay_routes.invoke({"limit": 10})),
    ("get_delay_by_month", lambda: get_delay_by_month.invoke({})),
    ("get_delay_by_hour", lambda: get_delay_by_hour.invoke({})),
    ("get_delay_causes_breakdown", lambda: get_delay_causes_breakdown.invoke({})),
    ("get_flight_historical_stats", lambda: get_flight_historical_stats.invoke({**FLIGHT, "scheduled_dep": 1400})),
    ("get_cascade_risk_context", lambda: get_cascade_risk_context.invoke(
        {"origin": "Chicago, IL", "month": 3, "dep_hour": 14, "delay_minutes": 45.0})),
    ("find_alternative_flights", lambda: find_alternative_flights.invoke(
        {"origin": "Chicago, IL", "destination": "Denver, CO", "scheduled_dep": 1400, "exclude_airline": "AA"})),
    ("estimate_affected_passengers", lambda: estimate_affected_passengers.invoke(FLIGHT)),
    ("get_airport_ground_activity", lambda: get_airport_ground_activity.invoke(
        {"origin": "Chicago, IL", "scheduled_dep": 1400})),
    ("_lookup_route_distance", lambda: _lookup_route_distance("Chicago, IL", "Denver, CO")),
    ("routes_service._load_routes", lambda: routes_service._load_routes()),
]


def _median_ms(fn) -> float:
    fn()  # calentamiento
    times = []
    for _ in range(RUNS):
        start = time.perf_counter()
        fn()
        times.append((time.perf_counter() - start) * 1000)
    return statistics.median(times)


def main() -> None:
    print(f"| Tool | Mediana ({RUNS} ejecuciones) |")
    print("|---|---|")
    total = 0.0
    for name, fn in CASES:
        ms = _median_ms(fn)
        total += ms
        print(f"| `{name}` | {ms:,.0f} ms |")
    print(f"| **Total** | **{total:,.0f} ms** |")


if __name__ == "__main__":
    main()
