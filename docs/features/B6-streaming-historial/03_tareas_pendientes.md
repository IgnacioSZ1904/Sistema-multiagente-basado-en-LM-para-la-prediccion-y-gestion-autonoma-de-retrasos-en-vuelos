# Tareas pendientes: B6-streaming-historial

> Estado: 🟢 Implementado (pendiente: tu prueba manual y commit)
> Última actualización: 2026-11-29

## Bloque 1 — Preparación
- [x] T1.1 — (Ignacio) Commit de B5
- [x] T1.2 — Copiar el frontend completo de tu PC a la copia de trabajo

## Bloque 2 — Backend
- [x] T2.1 — `APP_DB_PATH` en settings, `.env.example` y `.gitignore`
- [x] T2.2 — `conversation_store.py` + tests
- [x] T2.3 — `stream_query()` en el supervisor + test
- [x] T2.4 — `QueryService.start()` con hilo y cola, `summarize()`, `execute()` sobre `start()` + tests
- [x] T2.5 — `history_service` sobre SQLite + tests reescritos
- [x] T2.6 — Rutas `/query/stream`, `/conversations`, `/drafts/{id}/send`; `lifespan` en `app.py` + tests
- [x] T2.7 — Suite completa y ruff en verde

## Bloque 3 — Frontend
- [x] T3.1 — `lib/sse.js`
- [x] T3.2 — `App.jsx` + `ConversationList.jsx`
- [x] T3.3 — `ChatPanel.jsx` (progreso, recarga, sondeo, borradores)
- [x] T3.4 — `DashboardPanel.jsx` y `npm run build` sin errores

## Bloque 4 — Tu PC y cierre
- [x] T4.1 — Copiar a tu PC; suite; arrancar API
- [ ] T4.2 — (Ignacio) Prueba manual: progreso, recargar a mitad, reiniciar backend, enviar borrador
- [x] T4.3 — README, `99_devlog.md` y comandos git
