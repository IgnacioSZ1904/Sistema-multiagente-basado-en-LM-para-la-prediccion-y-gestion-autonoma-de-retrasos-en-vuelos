# Tareas pendientes: B9-frontend-typescript

## Fase 1: base técnica

### Backend
- [x] T1. `schemas.py`: modelos `Metrics`, `ActivityEntry` y `NotificationEntry`, y `TypedDict` del estado en `QueryResponse`. Ajustar tests.
- [x] T2. `scripts/export_openapi.py` y `tests/unit/test_openapi_contract.py`.

### Frontend
- [x] T3. Dependencias y configuración: TypeScript, `tsconfig`, `vite.config.ts`, `engines`, scripts.
- [x] T4. `VITE_API_BASE_URL`: `api/config.ts`, `vite-env.d.ts`, `.env.example`.
- [x] T5. `npm run gen:api` → `src/api/schema.d.ts`; `api/client.ts` tipado.
- [x] T6. Migrar `lib/sse.ts` (tipos de eventos SSE a mano).
- [x] T7. Migrar `main`, `App` y los 4 componentes a `.tsx` con `strict`.
- [x] T8. ESLint 9 (`eslint.config.js`) sin errores.
- [x] T9. Vitest + Testing Library: tests de SSE, cliente y 2 componentes.
- [x] T10. README del frontend actualizado.
- [x] T11. Bloque del job `frontend` para `ci.yml` (lo pegas tú).
- [ ] T12. Verificación: pytest + lint/typecheck/test/build. Prueba manual tuya. Commit.

## Fase 2: interfaz

- [x] T13. Tailwind v4 + `shadcn init` (alias `@/`).
- [x] T14. Reescribir `App`, `ChatPanel` y `ProgressSteps` con Tailwind/shadcn.
- [x] T15. Reescribir `ConversationList` y `RouteExplorer`.
- [x] T16. `DashboardPanel` con tarjetas KPI y gráficos Recharts.
- [x] T17. Eliminar `styles.css`; revisar el modo móvil.
- [ ] T18. Verificación: comandos y revisión visual tuya. Commit.

## Cierre

- [ ] T19. `99_devlog.md`, actualizar el backlog del documento de auditoría y la memoria.
