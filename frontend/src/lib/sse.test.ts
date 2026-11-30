import { afterEach, describe, expect, it, vi } from 'vitest'
import { parseSseBlock, postEventStream, type QueryStreamEvent } from './sse'

/** Respuesta de `fetch` cuyo cuerpo llega en los trozos indicados (como en la red). */
function streamResponse(chunks: string[], status = 200): Response {
  const encoder = new TextEncoder()
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
      controller.close()
    },
  })
  return new Response(body, { status })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('parseSseBlock', () => {
  it('lee el nombre del evento y su JSON', () => {
    expect(parseSseBlock('event: start\ndata: {"message_id": 3}')).toEqual({
      event: 'start',
      data: { message_id: 3 },
    })
  })

  it('usa "message" si el bloque no trae nombre de evento', () => {
    expect(parseSseBlock('data: {}')?.event).toBe('message')
  })

  it('devuelve null si el bloque no trae datos', () => {
    expect(parseSseBlock(': comentario')).toBeNull()
  })
})

describe('postEventStream', () => {
  it('reconstruye eventos partidos entre trozos y con saltos CRLF', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        streamResponse([
          'event: start\r\ndata: {"conversation_id": "c1", "mess',
          'age_id": 7}\r\n\r\nevent: ping\ndata: {}\n\n',
        ]),
      ),
    )
    const events: QueryStreamEvent[] = []

    await postEventStream('http://api/query/stream', { query: 'x' }, (event) => events.push(event))

    expect(events).toEqual([
      { event: 'start', data: { conversation_id: 'c1', message_id: 7 } },
      { event: 'ping', data: {} },
    ])
  })

  it('envía el cuerpo como JSON por POST', async () => {
    const fetchMock = vi.fn().mockResolvedValue(streamResponse([]))
    vi.stubGlobal('fetch', fetchMock)

    await postEventStream('http://api/query/stream', { query: 'hola' }, () => {})

    expect(fetchMock).toHaveBeenCalledWith('http://api/query/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query: 'hola' }),
    })
  })

  it('traduce un 404 a "la conversación ya no existe"', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 404 })))

    await expect(postEventStream('http://api/query/stream', {}, () => {})).rejects.toThrow(
      'La conversación ya no existe',
    )
  })
})
