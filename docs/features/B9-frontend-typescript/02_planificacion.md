# Planificación: B9-frontend-typescript

## 1. Enfoque técnico

B9 se hace en **dos fases** (P1b), cada una cerrada con tests verdes y un commit tuyo.

- **Fase 1, base técnica.** No hay cambio visual.
  - Todo `frontend/src` pasa a `.ts/.tsx` de una vez (P2a).
  - Los tipos de la API se generan desde `/openapi.json` (P3a), tras dar modelos concretos al backend (P4a).
  - Se añaden ESLint (P8 y P9 van aquí), Vitest y un job de CI.
- **Fase 2, interfaz.**
  - Tailwind + shadcn/ui sustituyen a `styles.css` (P5a).
  - El panel gana gráficos con Recharts (P6a).
  - La revisas en el navegador antes de cerrar.

La URL de la API pasa a `VITE_API_BASE_URL` (P7a) en la fase 1.

## 2. Decisiones de diseño

| Decisión | Alternativas | Justificación |
|---|---|---|
| Migración completa a TS (P2a) | `allowJs` incremental | 8 ficheros pequeños; evita una base mixta |
| `strict: true` en `tsconfig` | Modo laxo | Es lo que da valor real al tipado (detecta `null`/`undefined`) |
| Tipos generados con `openapi-typescript` y **commiteados** en `src/api/schema.d.ts` (P3a) | Generarlos en CI levantando el backend | CI más simple. Un test de backend comprueba que el fichero está al día (ver abajo) |
| **Test de sincronía del contrato**: `scripts/export_openapi.py` vuelca el OpenAPI; un test pytest compara su hash con el guardado en el frontend | Confiar en que se regenera a mano | Si cambias un `response_model` y olvidas `npm run gen:api`, CI falla y te avisa |
| Modelos Pydantic concretos en `DashboardResponse` (P4a) | `dict[str, Any]` | El panel recibe tipos reales: `Metrics`, `ActivityEntry`, `NotificationEntry` |
| **Reutilizar los `TypedDict` de `graph/state.py`** (`DelayPrediction`, `DisruptionProposal`…) en `QueryResponse` y `ActivityEntry` | Duplicarlos como `BaseModel` | Pydantic v2 acepta `TypedDict` directamente; una sola fuente de verdad |
| Cliente `fetch` propio tipado (`api.ts`) | `openapi-fetch`, axios | Son 6 llamadas; los tipos generados bastan, sin dependencia extra |
| Tipos de eventos SSE escritos a mano en `lib/sse.ts` | Generarlos | Los eventos SSE no aparecen en OpenAPI |
| ESLint 9 (flat config) + `typescript-eslint` + `react-hooks` | Biome | Es el estándar más extendido en ofertas |
| Vitest + Testing Library + jsdom (P8a) | Jest | Reutiliza la configuración de Vite; sin Babel |
| Node 22 LTS (`engines` y CI) | Node 20 | Node 20 ya está fuera de soporte |
| Tailwind v4 (plugin `@tailwindcss/vite`) + shadcn/ui (P5a) | CSS propio, MUI | Estándar actual; los componentes se copian al repo y son editables |
| Recharts (P6a) | Chart.js | API declarativa en JSX, encaja con React |
| Se mantienen React 18 y Vite 5 | Subir a React 19 / Vite 6 | Fuera del alcance; se evita mezclar migraciones |

## 3. Cambios por módulo

### Backend (fase 1)
- `api/schemas.py`:
  - nuevos modelos `Metrics`, `ActivityEntry` y `NotificationEntry`;
  - `DashboardResponse` los usa;
  - `QueryResponse.delay_prediction` y `QueryResponse.disruption_proposal` usan los `TypedDict` del estado.
- `scripts/export_openapi.py` (nuevo): escribe `frontend/openapi.json`.
- `tests/unit/test_openapi_contract.py` (nuevo): falla si `frontend/openapi.json` no coincide con `app.openapi()`.

### Frontend, fase 1
- `package.json`:
  - scripts `dev`, `build`, `lint`, `typecheck`, `test` y `gen:api`;
  - `engines.node >=22`.
- `tsconfig.json`, `tsconfig.node.json`, `vite.config.ts`, `eslint.config.js` y `vitest.setup.ts`.
- Configuración de la API:
  - `src/api/config.ts` lee `import.meta.env.VITE_API_BASE_URL`;
  - `src/vite-env.d.ts` declara su tipo;
  - nuevo `frontend/.env.example`.
- Código:
  - `src/api/schema.d.ts` es el fichero generado;
  - `src/api/client.ts` sustituye a `api.js` y tipa cada llamada con los tipos generados;
  - `lib/sse.ts`, `main.tsx`, `App.tsx` y `components/*.tsx` son la migración, sin cambiar el comportamiento.
- Tests en `src/**/*.test.ts(x)`:
  - el parser SSE;
  - el cliente de la API, con `fetch` simulado;
  - el render de `DashboardPanel` y `ConversationList`.
- `README.md` del frontend: comandos nuevos y variable de entorno.

### Frontend, fase 2
- Tailwind v4 y `shadcn init`, con el alias `@/` en `tsconfig` y Vite.
- Componentes shadcn: Card, Button, Badge, Input, Select, ScrollArea y Alert.
- Cada componente se reescribe con utilidades de Tailwind y `styles.css` se elimina.
- `DashboardPanel`:
  - barras de distribución de severidad;
  - tarjetas KPI (consultas y disrupciones);
  - línea de actividad por día.

### CI (lo pegas tú en `ci.yml`)
Job `frontend` con `setup-node@v4` (Node 22, caché de npm), `npm ci`, `lint`, `typecheck`, `test` y `build`, con `working-directory: frontend`. De paso quitas `OLLAMA_ENABLED`, pendiente de B13.

## 4. Riesgos y mitigación

| Riesgo | Mitigación |
|---|---|
| Un `TypedDict` no coincide con los datos reales y la respuesta da 500 | Los tests de API ya cubren estas rutas; si alguno falla, se ajusta el `TypedDict` (es lo correcto) |
| Regresión visual en la fase 2 | La revisas tú en el navegador antes del commit |
| `strict` destapa muchos errores | Esperado; se corrigen en la migración (es el objetivo) |
| El hash del OpenAPI cambia por el orden de las claves | Se serializa con `sort_keys=True` |

## 5. Verificación

- **Fase 1:**
  - pytest completo en verde, incluido el test de contrato;
  - `npm run lint`, `npm run typecheck`, `npm test` y `npm run build` en verde;
  - prueba manual tuya: una consulta en la web con el streaming.
- **Fase 2:**
  - los mismos comandos;
  - revisión visual tuya del chat, el panel con gráficos, el historial y el modo móvil.
