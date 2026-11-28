# Planificación: B1-sql-parametrizado

## 1. Enfoque técnico
Las 8 tools de `tools/analytical_tools.py` y `tools/disruption_tools.py` dejan de meter valores en el SQL con f-strings. El SQL pasa a ser una cadena fija con marcadores, y los valores se envían aparte a `con.execute(sql, params)`. Para eso, `_query()` acepta un segundo argumento `params`. El resultado de cada tool con valores normales no cambia.

## 2. Decisiones de diseño

| Decisión | Alternativas consideradas | Justificación |
|---|---|---|
| Parametrizar textos y números (P1-b) | Solo textos | Una única regla fácil de revisar: "ningún valor entra al SQL por f-string" |
| Añadir `params` a los dos `_query()` actuales (P2-a) | Módulo compartido `tools/db.py` | Cambio mínimo; la unificación encaja en B4 |
| **Marcadores con nombre (`$origin`) — pendiente de tu OK (P5)** | Posicionales (`?`) | Ver abajo |
| `hour` de `get_airport_ground_activity` se rellena en Python | Pasarlo como parámetro en el `SELECT` | Es el mismo valor de entrada; no hace falta pedírselo a la base de datos |

### P5. ¿`?` o `$nombre`? (decisión tuya)
DuckDB admite los dos estilos:

```python
# (a) Posicionales: el orden de la lista debe coincidir con el orden de los ?
con.execute("... WHERE OriginCityName = ? AND Month = ?", [origin, month])

# (b) Con nombre: un diccionario; el orden da igual
con.execute("... WHERE OriginCityName = $origin AND Month = $month",
            {"origin": origin, "month": month})
```

En tus consultas el umbral aparece en el `SELECT` antes que los filtros del `WHERE`, y `find_alternative_flights` añade un filtro opcional (`exclude_airline`). Con `?` hay que contar posiciones y es fácil equivocarse; con `$nombre` cada valor se ve junto a su uso y un mismo valor se puede repetir sin duplicarlo en la lista. **Recomiendo (b).** (a) es el estilo más común en otros drivers (SQLite, psycopg usa `%s`), por si prefieres lo más estándar.

## 3. Cambios por módulo

### `tools/analytical_tools.py`
- `_query(sql, params=None)` → `con.execute(sql, params or {})`.
- `get_top_delay_airports`, `get_top_delay_airlines`, `get_top_delay_routes`: `LIMIT $limit`, umbral como `$threshold`.
- `get_flight_historical_stats`: `$airline`, `$origin`, `$destination`, `$month`, `$dep_hour`, `$threshold`.
- `get_cascade_risk_context`: `$origin`, `$month`, `$window_start`, `$window_end`.
- Se quita `f` de las cadenas SQL: deja de ser posible interpolar por accidente.

### `tools/disruption_tools.py`
- `_query(sql, params=None)`, igual que arriba.
- `find_alternative_flights`: `$origin`, `$destination`, `$dep_hour`, `$window_end`, `$threshold`. El filtro opcional pasa a ser `AND ($exclude_airline = '' OR Marketing_Airline_Network != $exclude_airline)`: una sola consulta fija, sin construir SQL por partes.
- `estimate_affected_passengers`: `$airline`, `$origin`, `$destination`, `$month`.
- `get_airport_ground_activity`: `$origin`, `$dep_hour`; `hour` se añade en Python.

### `tests/unit/test_sql_safety.py` (nuevo)
- **Test estático, sin base de datos (P3-b):** analiza con `ast` el código de `tools/*.py` y falla si encuentra una f-string que contenga `SELECT`, `WHERE` o `FROM`. Funcionará en CI.
- **Tests con base de datos (`requires_db`, P3-a):**
  - Cada tool con texto acepta `"Martha's Vineyard, MA"` sin lanzar excepción y devuelve JSON válido.
  - Con `origin="x' OR '1'='1"` devuelve vacío o `sample_size = 0`, nunca filas de otras rutas.

No se modifica ningún test existente.

## 4. Contratos
Sin cambios: mismas firmas `@tool`, mismos campos JSON de salida.

## 5. Plan de pruebas
1. Antes de tocar nada: ejecutar `test_analytical_tools.py` y `test_disruption_tools.py` para tener una referencia.
2. Tras el cambio: los mismos tests + `test_sql_safety.py`, todos en verde.
3. Validación manual tuya: una consulta en el chat con una ciudad con apóstrofo.

Los tests los ejecuta Claude en una sesión en tu PC (P4). Comando:
```powershell
venv\Scripts\python -m pytest tests/unit/test_analytical_tools.py tests/unit/test_disruption_tools.py tests/unit/test_sql_safety.py -v
```

## 6. Plan de despliegue
No aplica: no hay datos ni esquemas que migrar. Git lo gestionas tú; te paso los comandos al final.

## 7. Estimación de complejidad
- Nº aproximado de tareas: 6
- Mayor incertidumbre: que DuckDB acepte parámetro en `LIMIT`. Si no, `limit` (ya validado como `int` por Pydantic) se pasa con `int(limit)` explícito y se documenta la excepción.
