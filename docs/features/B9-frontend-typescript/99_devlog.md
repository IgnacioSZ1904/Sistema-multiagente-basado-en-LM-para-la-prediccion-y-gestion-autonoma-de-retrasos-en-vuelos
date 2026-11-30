# Devlog: B9-frontend-typescript

## 30-11-2026 · Fase 1 (base técnica)

### Decisiones tomadas durante la ejecución
- **Actividad del panel con resúmenes tolerantes** (decisión de Ignacio).
  - `ActivityEntry` usa `DelaySummary` y `ProposalSummary`: solo los campos que pinta el panel, casi todos opcionales.
  - Motivo: `data/sgida.db` tiene consultas anteriores a B7 sin `disruption_probability`. Con los `TypedDict` completos, el panel daría error 500.
  - `QueryResponse` sí usa los `TypedDict` del estado, porque ahí los datos siempre son nuevos.
- **Vite 5 → 8 y Vitest 2 → 5** (decisión de Ignacio).
  - Con Vite 5, `npm audit` daba 6 avisos (2 críticos en Vitest 2, varios de Vite que afectan a Windows). Ahora da 0.
  - Requiere Node ≥ 22.12. React se queda en la 18.
- **TypeScript 5.9, no 7.** `typescript-eslint` aún no admite TS ≥ 6.1.
- **ESLint 9, no 10.** Es lo que decía el plan; además, todos los plugins lo admiten.
- **`ProgressStep` como modelo Pydantic** en `MessageOut.progress`. No estaba en el plan; da tipo a los pasos en vivo.
- **Test de contrato sin hash.** Compara directamente el JSON guardado con `app.openapi()`; es equivalente y el fallo es más legible. Se mantiene `sort_keys=True` en la exportación.

### Lo que destapó TypeScript
- El mensaje temporal del usuario en `ChatPanel` no tenía `progress`. En JS no fallaba de casualidad, porque solo se lee en mensajes del asistente. Ahora lleva `progress: []`.
- La nueva regla `react-hooks/set-state-in-effect` (react-hooks 7) marcó la carga del panel.
  - `DashboardPanel` pasa al mismo patrón que el resto: promesa con `cancelled` y `reloadKey` para «Actualizar».
  - Efecto visible: el botón muestra «Actualizando…» también en la primera carga.

### Cambios
- **Backend:**
  - `api/schemas.py`: `DelaySummary`, `ProposalSummary`, `ActivityEntry`, `Metrics`, `NotificationEntry` y `ProgressStep`.
  - `scripts/export_openapi.py`.
  - Tests: `tests/unit/test_openapi_contract.py` y un test de panel con una consulta antigua.
- **Frontend:**
  - Todo en `.ts/.tsx` con `strict` y `noUncheckedIndexedAccess`.
  - `src/api/{config,client}.ts` y `schema.d.ts`, que es el generado.
  - `src/lib/{sse,errors}.ts`, con los eventos SSE como unión discriminada.
  - Configuración: `eslint.config.js`, `tsconfig*.json`, `vite.config.ts`, `vitest.setup.ts`, `.env.example` y `openapi.json`.
  - README.
- `.gitignore`: `frontend/dist/`.

### Verificación (nube)
- pytest: **337 passed**. ruff: OK.
- Frontend: `lint`, `typecheck` y `build` OK; vitest con **13 tests** (4 ficheros); `npm audit` con 0 vulnerabilidades.
- Pendiente: prueba manual de Ignacio en el navegador y job de CI pegado en `ci.yml`.

## 30-11-2026 · Fase 2 (interfaz)

### Decisiones tomadas durante la ejecución
- **Componentes shadcn escritos a mano.** La red de la sesión en la nube bloquea `ui.shadcn.com`, así que `npx shadcn init/add` no funciona allí. Los componentes son el código de shadcn (estilo new-york) copiado en `src/components/ui/`, que es justo lo que hace la CLI.
  - Hay un `components.json`, así que en tu PC `npx shadcn@latest add <componente>` funciona para añadir más.
  - Componentes: Button, Card, Badge, Input, Textarea, NativeSelect y Alert (con una variante `warning` propia).
- **NativeSelect en lugar del Select de Radix.** Son dos opciones; el `<select>` nativo es accesible y va mejor en móvil.
- **Sin ScrollArea.** Bastan `overflow-y-auto` y el scroll nativo.
- **Panel cargado bajo demanda** (`React.lazy`). Recharts pesa unos 440 kB. Ahora el chat inicial carga unos 200 kB (65 kB gzip) y el panel se descarga al abrir su pestaña.
- **Gráficos revisados con la guía de visualización.**
  - Severidad con colores de estado (de bueno a crítico) y el nombre en el eje, así que el color no es la única pista.
  - Consultas por día en barras apiladas azul/naranja; la paleta se validó para daltonismo.
  - Leyenda con texto en color de texto, tooltip y 2 px de separación entre segmentos.
  - La lista de actividad hace de vista en tabla.
- **Mejoras pequeñas de paso:**
  - Fechas de la actividad en formato `es-ES`; antes salía el ISO en bruto.
  - Severidad en español en la lista («alta» en lugar de «high»).
- Tema: variables de shadcn en `index.css` con el azul de SGIDA (`#2f80ed`) como primario. Solo modo claro, como antes.
- Se elimina `styles.css` (578 líneas).

### Verificación (nube)
- `lint`, `typecheck` y `build` OK; vitest con **16 tests** (5 ficheros, con los nuevos de `lib/dashboard.ts`).
- Capturas con Playwright y API simulada, en escritorio (1366 px) y móvil (390 px), del chat y del panel. Sin errores de consola.
- Backend sin cambios en la fase 2 (pytest: 337 en la fase 1).
