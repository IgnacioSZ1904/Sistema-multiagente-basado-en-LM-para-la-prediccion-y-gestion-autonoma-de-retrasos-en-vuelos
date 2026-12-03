# Análisis: B12-readme-portfolio

## Petición original

Backlog de la auditoría: «**B12** (docs). README de portfolio y arreglar la referencia a `AGENTS.md`».

## Objetivo

Que el README sirva a dos lectores a la vez:

1. **Quien evalúa** (reclutador, tribunal, entrevistador): en 1-2 minutos debe entender qué hace SGIDA, cómo está construido, qué resultados tiene y qué decisiones técnicas tomaste.
2. **Quien lo ejecuta**: instalar y arrancar sin dudas.

Hoy el README cubre bien el punto 2, pero no el 1.

## Estado actual (revisado el 03-12)

`README.md` (15 KB, 210 líneas) es una guía de instalación muy completa que ha ido creciendo evolutivo a evolutivo. Problemas:

| # | Problema | Dónde |
|---|---|---|
| 1 | Enlace roto: cita `AGENTS.md`, que no existe. La metodología está en `CLAUDE.md` (cuyo título es «AGENTS.md — …»), pero `CLAUDE.md` está en `.gitignore`: **en GitHub no se ve**. | sección Metodología |
| 2 | `CLAUDE.md` describe ficheros que no usamos en los evolutivos B* (`04_lecciones_aprendidas.md`, HTML de revisión con `docs/templates/review-template.html`, que no existe). | `CLAUDE.md` |
| 3 | Datos desactualizados: «Frontend: React + Vite» (desde B9 es TypeScript) y `frontend/src/api.js` (ya no existe; ahora `frontend/src/api/`). | Stack, paso 4 |
| 4 | Afirmaciones que no se sostienen: «predicción de retrasos **en tiempo real**» (es histórico 2018-2023, sin datos en vivo). | Funcionalidades |
| 5 | No hay resultados: ni métricas del eval del LLM (`docs/evaluacion.md`), ni del modelo ML (`docs/model_card.md`), ni latencias. Es lo que más diferencia un proyecto de portfolio. | — |
| 6 | No hay imagen: ni diagrama de arquitectura, ni captura/GIF de la app. | — |
| 7 | Mezcla portada y manual: Ollama en CPU, opciones de `sgida-eval`, normalización (B15), detalles de B16… útiles, pero entierran lo importante. | pasos 1, 7, 8 |
| 8 | Sin licencia, sin autor/contacto, sin sección de limitaciones. | — |
| 9 | La estructura de carpetas no incluye `evals/`, `evaluation/` ni `docs/`. | Estructura |

## Alcance

**Dentro:** `README.md`, el destino del enlace de metodología, un documento nuevo en `docs/` con lo que salga del README, diagrama, capturas (las haces tú), licencia y un test de enlaces.

**Fuera:** reescribir la memoria del TFG, `frontend/README.md` más allá de corregir datos, Docker (B8) y las cifras definitivas del eval (van en la tanda final; el README se actualizará entonces).

## Preguntas

### P1. ¿Qué hacemos con la referencia a `AGENTS.md`?

- A: versionar `CLAUDE.md` tal cual como `AGENTS.md`. Rápido, pero publica una plantilla genérica con partes que no aplicamos (problema 2) y un ejemplo inventado («Sequelize»).
- **B (recomendada):** crear `docs/metodologia.md`, corto y fiel a lo que hacemos de verdad (01 análisis → decisión humana → 02 → 03 → implementación + 99 devlog, tests y CI, eval aparte), con enlaces a 2-3 evolutivos como ejemplo (B1, B7, B11). El README enlaza ahí. `CLAUDE.md` sigue siendo tu fichero local para el agente.
- C: quitar la sección. Pierdes algo que te diferencia: trabajar con IA de forma disciplinada y trazable es muy valorado ahora.

### P2. ¿Idioma?

- A: todo en español. Coherente con el TFG y los docs, pero limita a lectores que no hablan español.
- B: todo en inglés. Más alcance internacional, pero choca con el resto del repo (docs, código comentado en español).
- **C (recomendada):** español, con un resumen de 4-5 líneas en inglés al principio («TL;DR in English»). Coste casi nulo y cubre a un reclutador extranjero.
- D: bilingüe completo (`README.md` + `README.en.md`). Doble mantenimiento.

### P3. ¿Cómo se organiza?

- **A (recomendada):** README de portada + guía aparte.
  - `README.md` (~120-150 líneas): qué es, demo, arquitectura, resultados, decisiones técnicas destacadas (cada una con enlace a su evolutivo), inicio rápido (solo Groq, 5 comandos), limitaciones, autor.
  - `docs/guia-desarrollo.md`: todo lo operativo que sale del README (Ollama en CPU, reentrenar, opciones de `sgida-eval`, normalización, endpoints, tests y CI). No se pierde nada, se mueve.
- B: mantener el README actual, corregir los errores y añadir arriba las secciones de portfolio. Menos cambios, pero sigue siendo largo (~250 líneas).

### P4. ¿Diagrama de arquitectura?

- **A (recomendada):** Mermaid dentro del README. GitHub lo dibuja solo, es texto (se versiona y se edita fácil) y muestra el grafo: supervisor híbrido → analítico / disrupción / comunicación, con DuckDB, modelo ML y LLM (Groq/Ollama).
- B: imagen PNG hecha con una herramienta (draw.io, Excalidraw). Más bonita, pero cada cambio exige regenerarla.

### P5. ¿Demo visual?

Necesita la app corriendo con Groq en tu PC, así que la parte de capturar la haces tú (te doy los pasos exactos: qué consulta escribir, qué pestaña, tamaño de ventana y herramienta, por ejemplo ScreenToGif).

- **A (recomendada):** un GIF corto (~15 s) del chat con una consulta de disrupción + una captura del panel de estado, en `docs/img/`.
- B: solo dos capturas estáticas. Más fácil, menos impacto.
- C: sin demo.

### P6. ¿Cifras ahora o tras la eval final?

Las mediciones definitivas con los 3 modelos van en la tanda final (B18-B22 después). Hoy ya hay cifras reales en `docs/evaluacion.md` y `docs/model_card.md`.

- **A (recomendada):** poner ahora una tabla corta de resultados con las cifras actuales y su fecha (p. ej. gpt-oss-120b: 93 % de extracción exacta en 50 consultas y 100 % en el grafo completo con 20; latencia p50 ~2 s con Groq frente a ~90 s con qwen3:1.7b en CPU; métrica principal del modelo ML), enlazando a los informes. Se apunta en `03_tareas_pendientes` de la eval final actualizarla.
- B: solo enlaces a los informes, sin cifras, hasta la eval final.

### P7. ¿Sección de limitaciones?

- **A (recomendada):** sí, breve y honesta: datos históricos 2018-2023 sin feed en vivo, solo EE. UU., notificaciones simuladas, Ollama en CPU lento, eval de 53 consultas. Corrige el «tiempo real». En una entrevista, saber dónde falla tu sistema suma.
- B: no.

### P8. ¿Licencia y autor?

En un TFG de la UMA el autor conserva normalmente los derechos, pero conviene que lo confirmes con tu tutor o la normativa del centro antes de publicar con licencia abierta.

- **A (recomendada):** licencia MIT (la más común en portfolios: deja ver y reutilizar el código), fichero `LICENSE` + sección «Autor» con tu nombre, enlace a LinkedIn y mención al TFG (Universidad de Málaga, año). Me pasas el enlace de LinkedIn.
- B: sin licencia (por defecto, todos los derechos reservados) y decirlo en el README.
- C: esperar a confirmar con el tutor y dejar solo «Autor».

### P9. ¿Cómo se comprueba?

- **A (recomendada):** un test `tests/unit/test_docs_links.py` que recorre los enlaces relativos de `README.md` y `docs/*.md` y falla si alguno apunta a un fichero que no existe. Habría detectado lo de `AGENTS.md`, y corre en CI. Más tu revisión visual del README en GitHub tras el push.
- B: solo revisión manual.

## Riesgos

- El repo tiene que ser **público** para que sirva de portfolio (y para que se vean el badge de CI y el GIF). Confírmamelo.
- Las cifras de P6A quedarán desfasadas hasta la eval final; por eso llevan fecha.
- Mover contenido a `docs/guia-desarrollo.md` puede dejar enlaces internos rotos: lo cubre P9A.

## Criterios de aceptación

- Ningún enlace relativo roto en `README.md` y `docs/*.md` (test verde).
- El README responde, sin hacer scroll largo: qué es, cómo funciona, qué tal funciona y cómo arrancarlo.
- Ningún dato desactualizado (frontend, rutas, «tiempo real»).
- Todo lo operativo que sale del README está en `docs/guia-desarrollo.md`.

## Recomendación

1B, 2C, 3A, 4A, 5A, 6A, 7A, 8A y 9A.

## Decisiones de Ignacio (03-12)

1B, 2A (solo español de momento), 3A, 4A, 5C (sin demo de momento), 6A, 7A, 9B (revisión manual, sin test de enlaces).

P8: el TFG es propiedad intelectual compartida con la UMA, así que la licencia debe ser más restrictiva que MIT. Opciones: todos los derechos reservados (recomendada mientras la UMA no confirme otra), CC BY-NC-ND 4.0 o PolyForm Noncommercial. Elegida: **todos los derechos reservados** (03-12).
