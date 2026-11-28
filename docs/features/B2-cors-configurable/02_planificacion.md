# Planificación: B2-cors-configurable

## 1. Enfoque técnico
`config/settings.py` lee una lista de orígenes permitidos de `CORS_ORIGINS` (separados por comas). `backend/app/api/app.py` configura `CORSMiddleware` con esa lista, sin credenciales y solo con los métodos y cabeceras que usa la API. Un test nuevo comprueba que un origen permitido recibe permiso y uno ajeno no.

## 2. Decisiones de diseño
| Decisión | Alternativas consideradas | Justificación |
|---|---|---|
| `CORS_ORIGINS` separado por comas (P1-a) | JSON | Habitual en `.env`, sin comillas que escapar |
| `allow_credentials=False` (P2-a) | `True` | El frontend no envía cookies; se activará con el login |
| `GET`, `POST` y `Content-Type` (P3-a) | `"*"` | Mínimo privilegio |
| `test_cors.py` nuevo (P4) | Añadirlo a `test_api_routes.py` | Sin base de datos ni Ollama: apto para CI |
| Valor por defecto `http://localhost:5173,http://127.0.0.1:5173` | Sin valor por defecto (obligar a configurarlo) | El proyecto sigue funcionando en local sin tocar `.env` |
| Limpiar espacios y entradas vacías al leer la lista | Usarla tal cual | `"a, b"` o una coma final no deben crear orígenes inválidos |

## 3. Cambios por módulo

### `config/settings.py`
```python
def _parse_csv(value: str) -> list[str]:
    """'a, b,' -> ['a', 'b']"""
    return [item.strip() for item in value.split(",") if item.strip()]

class Settings:
    # --- API -----------------------------------------------------------
    CORS_ORIGINS: list[str] = _parse_csv(
        os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    )
```

### `backend/app/api/app.py`
```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=Settings.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
```

### `.env.example`
- Añadir `CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173` con un comentario.

### `tests/unit/test_cors.py` (nuevo)
- `GET /api/health` con `Origin: http://localhost:5173` → respuesta con `Access-Control-Allow-Origin: http://localhost:5173`.
- Mismo `GET` con `Origin: https://evil.example` → sin esa cabecera.
- *Preflight* (`OPTIONS`) desde un origen permitido pidiendo `POST` → 200; pidiendo `DELETE` → rechazado.
- Respuesta sin `Access-Control-Allow-Credentials: true`.
- `_parse_csv(" a, b ,, ")` → `["a", "b"]`.

## 4. Contratos
Sin cambios en rutas ni schemas.

## 5. Plan de pruebas
- Automático: `test_cors.py` + `test_api_routes.py` (no deben depender de Ollama).
- Manual (tú): levantar backend y frontend y hacer una consulta en el chat.

## 6. Despliegue
Al desplegar, añadir la URL pública del frontend a `CORS_ORIGINS`. Lo documento en `.env.example`.

## 7. Estimación de complejidad
- Nº aproximado de tareas: 5
- Mayor incertidumbre: ninguna relevante.
