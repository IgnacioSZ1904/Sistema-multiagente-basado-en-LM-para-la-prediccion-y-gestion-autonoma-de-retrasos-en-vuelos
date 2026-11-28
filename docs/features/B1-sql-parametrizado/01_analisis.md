# Análisis: B1-sql-parametrizado

## 1. Petición original
> "Para D3 quiero aplicar A y B metelo en el backlog" → B1 del backlog: pasar todas las tools a SQL parametrizado y añadir tests con ciudades con apóstrofo.

## 2. Objetivo
Eliminar la inyección SQL en las tools de los agentes. Hoy los valores que genera el LLM (aerolínea, ciudades) se pegan dentro del texto SQL con f-strings. El objetivo es pasarlos como **parámetros** separados, para que la base de datos nunca los interprete como código. De paso se arregla un bug real: una ciudad con apóstrofo rompe la consulta.

## 3. Estado actual del proyecto

### 3.1 Qué es la inyección SQL (explicado con tu código)
En `tools/disruption_tools.py` la consulta se construye así:

```python
sql = f"""... WHERE OriginCityName = '{origin}' AND DestCityName = '{destination}' ..."""
```

Si `origin` vale `Chicago, IL`, el SQL queda bien. Pero `origin` lo genera el LLM a partir de lo que escribe el usuario, así que puede valer cualquier cosa:

| Valor de `origin` | SQL resultante | Efecto |
|---|---|---|
| `Martha's Vineyard, MA` | `... = 'Martha's Vineyard, MA'` | **Error de sintaxis**: el apóstrofo cierra la cadena antes de tiempo. Bug funcional |
| `x' OR '1'='1` | `... = 'x' OR '1'='1'` | La condición siempre es verdadera: devuelve datos de todas las rutas |
| `x' UNION SELECT * FROM read_csv('C:/Users/.../.env') --` | ... | DuckDB puede **leer ficheros locales** aunque la conexión sea `read_only`: se podría filtrar tu `.env` |

El usuario no necesita acceso al código: le basta con escribir en el chat algo que convenza al LLM de usar ese texto como argumento (*prompt injection* → *SQL injection*).

### 3.2 La solución: consultas parametrizadas
```python
sql = "... WHERE OriginCityName = ? AND DestCityName = ? ..."
con.execute(sql, [origin, destination])
```
El SQL y los valores viajan **por separado**: DuckDB compila primero la consulta y después rellena los `?` como datos, nunca como código. Un apóstrofo pasa a ser un carácter más. Tu propio código ya lo hace bien en un sitio: `agents/analytical_agent.py::_lookup_route_distance` usa `?`. El objetivo es que todo el proyecto siga ese patrón.

### 3.3 Inventario de consultas afectadas

| Fichero | Función | Valores de texto inyectables | Valores numéricos interpolados |
|---|---|---|---|
| `tools/analytical_tools.py` | `get_top_delay_airports` | — | `limit`, umbral |
| | `get_top_delay_airlines` | — | `limit`, umbral |
| | `get_top_delay_routes` | — | `limit` |
| | `get_flight_historical_stats` | `airline`, `origin`, `destination` | `month`, `dep_hour`, umbral |
| | `get_cascade_risk_context` | `origin` | `month`, ventana horaria |
| `tools/disruption_tools.py` | `find_alternative_flights` | `origin`, `destination`, `exclude_airline` | horas, umbral |
| | `estimate_affected_passengers` | `airline`, `origin`, `destination` | `month` |
| | `get_airport_ground_activity` | `origin` | `dep_hour` |

**Ya correctos:** `agents/analytical_agent.py::_lookup_route_distance`, `backend/app/services/routes_service.py` (sin valores externos), `data/train_delay_model.py` (sin valores del usuario).

Los numéricos son menos peligrosos: el decorador `@tool` valida con Pydantic que `limit` o `month` sean `int`, así que el LLM no puede colar texto ahí. El umbral viene de `.env`, no del usuario.

### 3.4 Tests existentes
- `tests/unit/test_analytical_tools.py` y `tests/unit/test_disruption_tools.py` prueban las tools contra la base de datos real (marcados `requires_db`, se saltan si no existe).
- Ningún test prueba valores con apóstrofo ni intentos de inyección.

## 4. Alcance
### Dentro de alcance
- Las 8 funciones de la tabla 3.3.
- Añadir parámetro `params` a `_query()` en ambos ficheros.
- Tests nuevos: ciudad con apóstrofo e intento de inyección.

### Fuera de alcance
- Unificar los dos `_query()` duplicados y compartir conexión → B4 (D3-B).
- Base de datos mini para CI → B3.
- Cambiar resultados o lógica de las tools: el comportamiento con valores normales debe quedar idéntico.

## 5. Riesgos y dependencias
| Riesgo | Probabilidad | Impacto | Mitigación |
|---|---|---|---|
| Cambiar el resultado de alguna consulta sin querer | Baja | Alto | Los tests existentes deben seguir pasando sin tocarlos |
| DuckDB no acepte `?` en alguna posición (p. ej. `LIMIT ?`) | Media | Bajo | Comprobarlo en la ejecución; si falla, ese entero (ya validado por Pydantic) se deja con `int()` explícito |
| No poder ejecutar los tests desde aquí | Baja | Medio | Sesión en el PC de Ignacio (P4) |

## 6. Preguntas abiertas (decisiones tuyas)
- [x] **P1. ¿Parametrizar también los números?** (a) Solo textos, que es donde está el riesgo. (b) Todo, para que haya una sola regla ("ningún valor entra en el SQL por f-string") fácil de revisar. *Recomiendo (b).* → **Decidido: (b).**
- [x] **P2. ¿Dónde está la mejora?** (a) Añadir `params` a los dos `_query()` actuales (cambio mínimo). (b) Crear ya un módulo compartido `tools/db.py`. *Recomiendo (a)*: (b) encaja mejor en B4, donde rediseñaremos la conexión. → **Decidido: (a).**
- [x] **P3. ¿Cómo probarlo?** (a) Tests contra la base de datos real con `requires_db`, como los actuales. (b) Además, un test sin base de datos que compruebe que ningún SQL de `tools/` contiene `'{`. *Recomiendo (a)+(b)*: (b) evita que alguien reintroduzca el fallo y funcionará en CI. → **Decidido: (a)+(b).**
- [x] **P4. ¿Cómo ejecutamos tests y git?** Puedo editar tus ficheros, pero para lanzar `pytest` y crear la rama `feature/sql-parametrizado` necesito una sesión en tu PC (te saldrá un aviso para aprobarla). La alternativa es que lo ejecutes tú y me pegues el resultado. → **Decidido: Claude ejecuta los tests en una sesión en el PC; git lo gestiona Ignacio (Claude le da los comandos).**

## 7. Criterios de aceptación
- [ ] Ninguna consulta en `tools/` construye SQL con valores en f-string.
- [ ] Una consulta con `origin="Martha's Vineyard, MA"` no lanza error.
- [ ] Una consulta con `origin="x' OR '1'='1"` devuelve vacío o "sin datos", nunca datos de otras rutas.
- [ ] Todos los tests existentes siguen pasando sin modificarlos.
