# Análisis: B2-cors-configurable

## 1. Petición original
> B2 (D5) del backlog: "Arreglar CORS: orígenes en variable de entorno."

## 2. Objetivo
Que la API solo acepte peticiones del navegador desde los orígenes que tú decidas (hoy, el frontend de Vite), configurables en `.env` en lugar de escritos en el código. Hoy acepta cualquier web.

## 3. Estado actual del proyecto

### 3.1 Qué es CORS (explicado con tu proyecto)
Tu frontend se sirve en `http://localhost:5173` y la API en `http://127.0.0.1:8000`. Son **orígenes distintos** (cambia el puerto), así que el navegador, por seguridad, bloquea que el JavaScript del frontend lea las respuestas de la API... salvo que la API diga explícitamente "este origen tiene permiso". Esa respuesta es la cabecera `Access-Control-Allow-Origin`, y quien la gestiona en FastAPI es `CORSMiddleware`.

CORS **solo protege a usuarios de navegador**: `curl` o un script ignoran CORS. Sirve para que una web cualquiera que visites no pueda usar tu navegador para llamar a tu API.

### 3.2 Configuración actual (`backend/app/api/app.py`)
```python
CORSMiddleware(
    allow_origins=["*"],        # cualquier origen
    allow_credentials=True,     # con cookies / cabeceras de autenticación
    allow_methods=["*"],
    allow_headers=["*"],
)
```

| Problema | Por qué importa |
|---|---|
| `"*"` + `allow_credentials=True` | La especificación CORS prohíbe esa combinación. Starlette la "resuelve" devolviendo el origen que llegue, así que **cualquier web** queda autorizada, también con credenciales. Hoy no hay login, así que el impacto real es bajo, pero en cuanto añadas autenticación sería una vulnerabilidad |
| Credenciales activadas sin usarse | El frontend (`fetch` en `ChatPanel.jsx`) no envía cookies ni `credentials: 'include'`. Es permiso sobrante |
| Valores escritos en el código | Para desplegar (otra URL) hay que tocar código en vez de `.env` |

### 3.3 Tests existentes
`tests/integration/test_api_routes.py` prueba las rutas con `TestClient`. Ningún test comprueba cabeceras CORS.

## 4. Alcance
### Dentro de alcance
- Nueva variable `CORS_ORIGINS` en `config/settings.py` y `.env.example`.
- `app.py` usa esa lista y una configuración mínima.
- Tests de CORS.

### Fuera de alcance
- Autenticación o límite de peticiones (otro evolutivo, si lo decides).
- Mover la URL del frontend a variable de entorno → B9 (frontend).

## 5. Riesgos y dependencias
| Riesgo | Probabilidad | Impacto | Mitigación |
|---|---|---|---|
| El frontend deje de poder llamar a la API | Media | Alto | El valor por defecto incluye `localhost:5173` y `127.0.0.1:5173`; test que lo comprueba + prueba manual |
| Olvidar el origen al desplegar | Media | Medio | Documentarlo en `.env.example` y README |

## 6. Preguntas abiertas (decisiones tuyas)
- [ ] **P1. Formato de `CORS_ORIGINS`.** (a) Lista separada por comas: `CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173`. (b) JSON: `["http://localhost:5173"]`. *Recomiendo (a)*: es lo habitual en `.env` y no obliga a escapar comillas.
- [ ] **P2. ¿`allow_credentials`?** (a) `False`, porque hoy no se envían cookies ni cabeceras de autenticación. (b) `True`, preparándolo para un login futuro. *Recomiendo (a)*: se activa cuando exista autenticación, con su justificación.
- [ ] **P3. Métodos y cabeceras.** (a) Solo lo que usa la API: `GET`, `POST` y la cabecera `Content-Type`. (b) Dejar `"*"`. *Recomiendo (a)*: principio de mínimo privilegio; si mañana añades `DELETE`, el test te avisará.
- [ ] **P4. Tests.** Añadir a `test_api_routes.py` (o a un `test_cors.py` nuevo, como prefieras): (1) un origen permitido recibe `Access-Control-Allow-Origin`; (2) `https://evil.example` no lo recibe. *Recomiendo `test_cors.py` nuevo*: no depende de la base de datos ni de Ollama, así que funcionará en CI.

## 7. Criterios de aceptación
- [ ] `app.py` no contiene `"*"` en la configuración CORS.
- [ ] Los orígenes se leen de `CORS_ORIGINS` y tienen un valor por defecto que hace funcionar el frontend en local.
- [ ] Un origen no listado no recibe `Access-Control-Allow-Origin`.
- [ ] El frontend sigue funcionando (validación manual tuya).
