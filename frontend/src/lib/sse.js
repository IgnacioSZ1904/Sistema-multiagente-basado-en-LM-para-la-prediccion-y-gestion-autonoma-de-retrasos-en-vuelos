/**
 * Lee una respuesta Server-Sent Events de una petición POST
 * (evolutivo B6-streaming-historial).
 *
 * El `EventSource` del navegador solo admite GET, así que se usa
 * `fetch` y se lee el cuerpo poco a poco con `getReader()`. Cada
 * mensaje SSE son líneas `event: ...` y `data: ...` terminadas en una
 * línea en blanco; un trozo leído puede traer medio mensaje, por eso se
 * acumula en `buffer` hasta encontrar la línea en blanco.
 *
 * @param {string} url
 * @param {object} body       Se envía como JSON.
 * @param {(event: string, data: object) => void} onEvent
 */
export async function postEventStream(url, body, onEvent) {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    throw new Error(response.status === 404 ? 'La conversación ya no existe' : 'No se pudo iniciar la consulta')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n')

    let separator
    while ((separator = buffer.indexOf('\n\n')) !== -1) {
      const block = buffer.slice(0, separator)
      buffer = buffer.slice(separator + 2)

      let event = 'message'
      const dataLines = []
      for (const line of block.split('\n')) {
        if (line.startsWith('event:')) event = line.slice(6).trim()
        else if (line.startsWith('data:')) dataLines.push(line.slice(5).trimStart())
      }
      if (dataLines.length > 0) onEvent(event, JSON.parse(dataLines.join('\n')))
    }
  }
}
