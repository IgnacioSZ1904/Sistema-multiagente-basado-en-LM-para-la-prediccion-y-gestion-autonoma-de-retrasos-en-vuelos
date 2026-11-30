# B9 · Frontend en TypeScript — 01 Análisis

## 1. Objetivo

Profesionalizar `frontend/`, que hoy es una demo funcional, para que aguante una revisión técnica de portfolio. Para ello:

- tipado estático alineado con la API;
- lint;
- UI más cuidada;
- gráficos en el panel;
- tests y CI.

## 2. Estado actual

| Pieza | Situación |
|---|---|
| Stack | React 18 + Vite 5, **JavaScript** puro, sin TypeScript, lint ni tests |
| `api.js` | URL fija `http://127.0.0.1:8000/api` (no configurable) |
| `lib/sse.js` (48 l.) | Parser SSE propio para `POST /api/query/stream` (B6) |
| `App.jsx` (~115 l.) | Layout, `/health`, aviso de privacidad Groq (B13) |
| `ChatPanel.jsx` (318 l.) | Chat, pasos en vivo (`ProgressSteps`, ya hecho en B6), borradores |
| `DashboardPanel.jsx` (107 l.) | Métricas y distribución de severidad **en texto/listas, sin gráficos** |
| `RouteExplorer.jsx` (87 l.), `ConversationList.jsx` (64 l.) | Selectores de ruta e historial |
| `styles.css` (578 l.) | CSS a mano, un único fichero |

En el backend, todas las rutas tienen `response_model` de Pydantic (`QueryResponse`, `HealthResponse`, `DashboardResponse`, `RoutesResponse`, `ConversationSummary/Detail`, `DraftSendResponse`). Por eso FastAPI ya publica `/openapi.json`, del que se pueden **generar los tipos TS automáticamente**.

Hay una limitación: `DashboardResponse` y `MessageOut.result` usan `dict[str, Any]`, así que esos campos llegarían a TS como `Record<string, unknown>`, sin tipo útil.

**Nota:** la "vista de pasos en vivo" del backlog ya existe desde B6. En B9 solo se tiparía y se pulirían sus estilos.

## 3. Conceptos

- **TypeScript:** JS con tipos. Detecta en compilación errores como un campo mal escrito o un `null` no controlado. Vite lo soporta sin configuración extra; `tsc --noEmit` solo comprueba los tipos.
- **openapi-typescript:** lee `/openapi.json` y genera `api-types.ts`. Si el backend cambia un campo, el frontend deja de compilar. Así el contrato queda verificado.
- **ESLint (+ typescript-eslint, react-hooks):** reglas de calidad, por ejemplo dependencias de hooks o variables sin usar.
- **Tailwind CSS:** utilidades CSS en el propio JSX, en lugar de un `styles.css` grande.
- **shadcn/ui:** componentes (Card, Button, Badge…) que se copian al repo, construidos sobre Tailwind y Radix.
- **Recharts:** librería de gráficos para React, declarativa y ligera.
- **Vitest + Testing Library:** tests unitarios y de componentes con la misma configuración de Vite.

## 4. Decisiones (con recomendación)

**P1 · Alcance de B9**
- a) Todo junto: TS + tipos + lint + Tailwind/shadcn + gráficos + tests.
- **b) (recomendada)** Dividirlo en dos fases dentro de B9:
  - Fase 1: TS + tipos generados + ESLint + Vitest + CI.
  - Fase 2: Tailwind/shadcn + gráficos.

  Cada fase es commiteable y la fase 1 no cambia nada visual, así que es fácil verificarla.

**P2 · Migración**
- **a) (recomendada)** Migrar todos los ficheros a `.ts/.tsx` de una vez. Son unas 8 piezas pequeñas y así no conviven JS y TS.
- b) Migración incremental con `allowJs`.

**P3 · Tipos de la API**
- **a) (recomendada)** Generarlos con `openapi-typescript` desde `/openapi.json` mediante un script `npm run gen:api`. El fichero generado se commitea para que CI no necesite levantar el backend.
- b) Escribirlos a mano.

**P4 · Tipar mejor el backend**
- **a) (recomendada)** Sustituir los `dict[str, Any]` de `DashboardResponse` por modelos Pydantic concretos (métricas, actividad, notificaciones). Es un cambio pequeño en el backend que da tipos reales al panel.
- b) Dejarlos como están y tipar a mano en el frontend.

**P5 · Estilos**
- **a) (recomendada)** Tailwind + shadcn/ui. Es el estándar actual que piden muchas ofertas.
- b) Mantener el CSS propio y solo ordenarlo.
- c) Una librería completa, por ejemplo MUI.

**P6 · Gráficos**
- **a) (recomendada)** Recharts para la distribución de severidad (barras) y la actividad reciente.
- b) Chart.js.

**P7 · URL de la API**
- **a) (recomendada)** Usar `VITE_API_BASE_URL`, con valor por defecto `http://127.0.0.1:8000/api`, y un `frontend/.env.example`. Esto prepara B8 (Docker).

**P8 · Tests del frontend**
- **a) (recomendada)** Vitest + Testing Library: parser SSE, cliente API y render básico de 2–3 componentes.
- b) Sin tests en B9.

**P9 · CI**
- **a) (recomendada)** Un job `frontend` en `ci.yml` con `npm ci`, `lint`, `tsc --noEmit`, `test` y `build`. Como `ci.yml` está protegido, te daría el bloque para que lo pegues tú.

## 5. Riesgos

- **Regresiones visuales con Tailwind.** Por eso propongo la fase 2 separada, con revisión tuya en el navegador.
- **SSE:** los eventos no salen en OpenAPI, así que sus tipos se escriben a mano en `lib/sse.ts`.
- **Node:** hay que fijar la versión, Node 20 LTS, en `package.json` (`engines`) y en CI.
