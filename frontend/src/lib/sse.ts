/**
 * Lee una respuesta Server-Sent Events de una petición POST
 * (evolutivo B6-streaming-historial; tipado en B9-frontend-typescript).
 *
 * El `EventSource` del navegador solo admite GET, así que se usa
 * `fetch` y se lee el cuerpo poco a poco con `getReader()`. Cada
 * mensaje SSE son líneas `event: ...` y `data: ...` terminadas en una
 * línea en blanco; un trozo leído puede traer medio mensaje, por eso se
 * acumula en `buffer` hasta encontrar la línea en blanco.
 */
import type { DraftOut, ProgressStep, QueryResponse } from '../api/client'

/**
 * Eventos que emite `POST /api/query/stream`. No aparecen en el OpenAPI
 * (FastAPI no describe el contenido de un stream), así que se escriben a
 * mano siguiendo `api/services/query_service.py` y `routes/query.py`.
 *
 * Es una "unión discriminada": según el valor de `event`, TypeScript sabe
 * qué forma tiene `data` dentro de cada rama de un `switch`.
 */
export type QueryStreamEvent =
  | { event: 'start'; data: { conversation_id: string; message_id: number } }
  | { event: 'agent_start'; data: ProgressStep }
  | { event: 'agent_end'; data: ProgressStep }
  | { event: 'final'; data: QueryResponse & { drafts: DraftOut[] } }
  | { event: 'error'; data: { message: string; message_id: number } }
  | { event: 'ping'; data: Record<string, never> }

/** Parte un bloque SSE (`event:` + `data:`) en nombre y datos. Devuelve null si no trae datos. */
export function parseSseBlock(block: string): { event: string; data: unknown } | null {
  let event = 'message'
  const dataLines: string[] = []
  for (const line of block.split('\n')) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    else if (line.startsWith('data:')) dataLines.push(line.slice(5).trimStart())
  }
  if (dataLines.length === 0) return null
  return { event, data: JSON.parse(dataLines.join('\n')) as unknown }
}

export async function postEventStream(
  url: string,
  body: unknown,
  onEvent: (message: QueryStreamEvent) => void,
): Promise<void> {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!response.ok || !response.body) {
    throw new Error(response.status === 404 ? 'La conversación ya no existe' : 'No se pudo iniciar la consulta')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n')

    let separator: number
    while ((separator = buffer.indexOf('\n\n')) !== -1) {
      const block = buffer.slice(0, separator)
      buffer = buffer.slice(separator + 2)
      const parsed = parseSseBlock(block)
      // El backend es la fuente de verdad de la forma de cada evento.
      if (parsed) onEvent(parsed as QueryStreamEvent)
    }
  }
}
