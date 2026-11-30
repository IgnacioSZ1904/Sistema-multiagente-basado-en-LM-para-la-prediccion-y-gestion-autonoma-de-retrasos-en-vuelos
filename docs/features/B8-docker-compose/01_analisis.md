# Análisis: B8-docker-compose

## 1. Petición original
> B8 (D7-B) del backlog: "Docker Compose (api + frontend + ollama)."

## 2. Objetivo
Que cualquiera (tú en otro PC, un reclutador, la CI) pueda levantar SGIDA completo con **un solo comando** (`docker compose up`), sin instalar Python, uv, Node ni configurar rutas, y obteniendo siempre el mismo entorno que el tuyo.

## 3. Estado actual

### 3.1 Cómo se arranca hoy
| Pieza | Cómo | Requisitos en la máquina |
|---|---|---|
| API | `uv run uvicorn sgida.api.app:app` | Python 3.13, uv, `uv sync` |
| Frontend | `npm run dev` (servidor de desarrollo Vite, puerto 5173) | Node, `npm install` |
| LLM | Ollama instalado en Windows, `ollama pull llama3.1` | Ollama |
| Datos | `data/Flight_Delay.parquet` (**638 MB**, no versionado) + `sgida-ingest` → `data/analytical_db.duckdb` (2 MB) | Descargar el dataset |
| Modelo | `models/delay_model.joblib` (16,5 MB, en git desde B7) | Nada |

### 3.2 Lo que impide meterlo en contenedores tal cual
1. **La vista `flights` guarda la ruta absoluta del Parquet** (`pipeline/ingestion.py`, B4): `read_parquet('C:\Users\...\Flight_Delay.parquet')`. Dentro de un contenedor el fichero está en otra ruta (`/app/data/...`), así que la `.duckdb` creada en Windows no sirve en Linux, ni la de un PC en otro. Es la nota que dejamos en B7 («la API aún necesita el Parquet»).
2. **El frontend tiene la URL de la API escrita a mano**: `frontend/src/api.js` → `http://127.0.0.1:8000/api`. Funciona en tu PC, pero no si la API está en otro host o puerto.
3. **El frontend solo se sirve en modo desarrollo** (`vite`): recarga en caliente, sin optimizar. Para desplegar se usa `vite build` (ficheros estáticos) servido por un servidor web.
4. **Ollama dentro de Docker en tu PC** iría solo por CPU (Iris Xe, sin GPU compatible) y con la sobrecarga de WSL2: tus llamadas ya tardan 250-315 s en nativo. Además, cada PC tendría que descargar el modelo (~4,7 GB llama3.1).
5. **Estado que debe sobrevivir** a reiniciar contenedores: `data/sgida.db` (historial, B6) y `data/notifications_log/`.

### 3.3 Conceptos
- **Imagen / contenedor**: una imagen es una «foto» del sistema (SO mínimo + Python + dependencias + código) construida con un `Dockerfile`; un contenedor es esa imagen en ejecución. Misma imagen → mismo comportamiento en cualquier máquina.
- **Docker Compose**: un `compose.yaml` describe varios contenedores (servicios), su red, volúmenes y variables, y los levanta juntos. Entre ellos se llaman por el nombre del servicio (`http://api:8000`, `http://ollama:11434`).
- **Volumen / bind mount**: forma de que un contenedor vea carpetas del host (p. ej. `./data` montada en `/app/data`). Lo que se escribe ahí sobrevive al contenedor.
- **Build multi-etapa**: un `Dockerfile` con una etapa que compila (instala dependencias, `vite build`) y otra final que solo copia el resultado. La imagen final es más pequeña y no lleva herramientas de compilación.
- **Proxy inverso (nginx)**: el contenedor del frontend sirve los estáticos y reenvía `/api/*` a la API. El navegador ve un único origen: no hace falta CORS ni saber dónde está la API.
- **Perfiles de Compose**: servicios marcados con `profiles: [ollama]` solo arrancan si se pide (`docker compose --profile ollama up`).
- **Healthcheck**: comando que Docker ejecuta periódicamente para saber si el servicio está listo; otros servicios pueden esperar a que lo esté (`depends_on: condition: service_healthy`).

## 4. Preguntas para ti

**P1. ¿Dónde corre el LLM?**
- a) Ollama como servicio opcional (perfil `ollama`). Por defecto la API usa el **Ollama de tu Windows** (`http://host.docker.internal:11434`), que ya tienes y es más rápido. Quien no lo tenga activa el perfil y Compose lo levanta. *(recomendada)*
- b) Ollama siempre dentro de Compose, como dice el backlog. Más «autocontenido», pero más lento en tu PC y descarga ~4,7 GB.
- c) Esperar a B13 (Groq por defecto) y no incluir Ollama: Compose sería solo api + frontend.

**P2. ¿Cómo resolvemos la ruta absoluta del Parquet?**
- a) La `.duckdb` guarda solo las tablas agregadas; la vista `flights` se crea **al abrir la conexión** (`config/db.py`) apuntando a `Settings.PARQUET_PATH`. Funciona en cualquier máquina y carpeta, también fuera de Docker. *(recomendada)*
- b) Ruta relativa en la vista: depende del directorio desde el que se arranque, frágil.
- c) Que el contenedor ejecute `sgida-ingest` al arrancar: tarda y oculta el problema en lugar de resolverlo.

**P3. ¿Cómo llegan los datos al contenedor?**
- a) Bind mount de `./data` (Parquet, `.duckdb`, historial, notificaciones). La imagen no lleva datos; quien no tenga el dataset ve un error claro con instrucciones. *(recomendada)*
- b) a) + **modo demo**: si no hay Parquet, usar la mini base de datos de los tests (`scripts/make_test_db.py`) para que cualquiera pueda probar la interfaz sin descargar 638 MB. Más trabajo, muy útil para portfolio.
- c) Copiar el Parquet dentro de la imagen: imagen de ~1 GB y datos atados al código. No recomendada.

**P4. ¿Cómo se sirve el frontend?**
- a) `vite build` + **nginx** con proxy `/api` → `api:8000`. `api.js` pasa a usar `/api` (relativo) por defecto, configurable con `VITE_API_BASE_URL` para el modo desarrollo. *(recomendada)*
- b) `vite` en modo desarrollo dentro del contenedor: más simple, pero no es cómo se despliega.

**P5. ¿Imagen de la API?**
- a) `python:3.13-slim` + uv, multi-etapa, `uv sync --locked --no-dev` (sin grupo `train`), usuario no root, healthcheck en `/api/health` (o el endpoint equivalente). *(recomendada)*
- b) Imagen oficial de uv (`ghcr.io/astral-sh/uv:python3.13-bookworm-slim`) en una sola etapa: más simple, algo más grande.

**P6. ¿CI?**
- a) Añadir un job que **construye** las dos imágenes (sin publicarlas), para detectar si un cambio rompe el `Dockerfile`. *(recomendada)*
- b) Construir y publicar en GitHub Container Registry: útil si se quisiera desplegar en un servidor; hoy no lo hay.
- c) Nada en CI.

**P7. ¿Entorno de desarrollo con Docker?**
- a) No: Docker para ejecutar/demostrar; para programar se sigue con `uv run` y `npm run dev`, como ahora. *(recomendada)*
- b) `compose.override.yaml` con recarga en caliente montando `src/`. Más cómodo si quisieras programar dentro de Docker; más configuración que mantener.

## 5. Requisito previo en tu PC
Docker Desktop para Windows (con WSL2). Si no lo tienes, habría que instalarlo antes de probar (el código se puede preparar y validar en la nube igualmente).
