import { useEffect, useRef, useState } from 'react'
import { API_BASE_URL } from '../api'
import { postEventStream } from '../lib/sse'

const initialForm = {
  query: '¿Qué aeropuertos tienen más retrasos?',
  optimization_criterion: 'min_passengers',
}

const OPTIMIZATION_CRITERIA = [
  { value: 'min_passengers', label: 'Minimizar pasajeros afectados' },
  { value: 'min_cost', label: 'Minimizar coste operativo' },
]

// Cada cuánto se vuelve a pedir una conversación con una consulta en curso
// que no estamos siguiendo por streaming (p. ej. tras recargar la página).
const POLL_MS = 10000

function formatElapsed(ms) {
  const totalSeconds = Math.max(0, Math.floor(ms / 1000))
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = String(totalSeconds % 60).padStart(2, '0')
  return `${minutes}:${seconds}`
}

async function fetchConversation(id) {
  const response = await fetch(`${API_BASE_URL}/conversations/${id}`)
  if (response.status === 404) return null
  if (!response.ok) throw new Error('No se pudo cargar la conversación')
  return response.json()
}

/** Sustituye el último paso del mismo agente (el que estaba «en curso») o lo añade. */
function replaceStep(progress, step) {
  const index = progress.map((candidate) => candidate.agent).lastIndexOf(step.agent)
  if (index === -1) return [...progress, step]
  return progress.map((candidate, i) => (i === index ? step : candidate))
}

function ProgressSteps({ progress, now }) {
  return (
    <ul className="progress-steps">
      {progress.map((step, index) => (
        <li key={`${step.agent}-${index}`} className={`progress-step progress-step--${step.status}`}>
          {step.status === 'done' ? '✓' : '⏳'} <strong>{step.label}</strong>
          {step.status === 'done'
            ? `: ${step.summary} (${formatElapsed(step.elapsed_ms)})`
            : ` trabajando… ${formatElapsed(now - new Date(step.started_at).getTime())}`}
        </li>
      ))}
    </ul>
  )
}

/**
 * Chat con progreso en directo (evolutivo B6-streaming-historial).
 *
 * - Al enviar, abre `POST /api/query/stream` y va mostrando los eventos.
 * - Los mensajes salen del backend (`GET /api/conversations/{id}`), así que
 *   sobreviven a recargar la página.
 * - Si hay una consulta en curso que no seguimos por streaming (recarga a
 *   mitad, conexión perdida), se consulta cada 10 s hasta que termine.
 */
export function ChatPanel({ conversationId, onConversationChange, onHistoryChange }) {
  const [form, setForm] = useState(initialForm)
  const [streaming, setStreaming] = useState(false)
  const [error, setError] = useState('')
  const [messages, setMessages] = useState([])
  const [sendingDraftId, setSendingDraftId] = useState(null)
  const [now, setNow] = useState(() => Date.now())

  // Conversación que acaba de crear nuestra propia consulta: sus mensajes ya
  // están en pantalla, así que no hay que recargarla del servidor.
  const ownConversationRef = useRef(null)
  // Consulta que estamos siguiendo. Si el usuario cambia de conversación, se
  // ignoran sus eventos (el backend la termina y la guarda igualmente).
  const activeStreamRef = useRef(null)

  // Cargar la conversación al cambiar de conversación (o al abrir la página).
  useEffect(() => {
    if (conversationId && conversationId === ownConversationRef.current) return
    ownConversationRef.current = null
    activeStreamRef.current = null
    setStreaming(false)
    setError('')

    if (!conversationId) {
      setMessages([])
      return
    }
    let cancelled = false
    fetchConversation(conversationId)
      .then((conversation) => {
        if (cancelled) return
        if (conversation) setMessages(conversation.messages)
        else onConversationChange(null) // se borró la base de datos: empezar de cero
      })
      .catch((requestError) => !cancelled && setError(requestError.message))
    return () => {
      cancelled = true
    }
  }, [conversationId]) // eslint-disable-line react-hooks/exhaustive-deps

  const hasRunning = messages.some((message) => message.status === 'running')

  // Bajar al último mensaje cuando cambia la conversación o llega progreso.
  const historyEndRef = useRef(null)
  useEffect(() => {
    historyEndRef.current?.scrollIntoView({ block: 'end' })
  }, [messages])

  // Sondeo de consultas en curso que no seguimos por streaming.
  useEffect(() => {
    if (streaming || !hasRunning || !conversationId) return
    const timer = setTimeout(async () => {
      try {
        const conversation = await fetchConversation(conversationId)
        if (conversation) {
          setMessages(conversation.messages)
          if (!conversation.messages.some((message) => message.status === 'running')) onHistoryChange()
        }
      } catch {
        setMessages((prev) => [...prev]) // reintentar en el siguiente ciclo
      }
    }, POLL_MS)
    return () => clearTimeout(timer)
  }, [messages, streaming, hasRunning, conversationId]) // eslint-disable-line react-hooks/exhaustive-deps

  // Reloj para el tiempo transcurrido del agente en curso.
  useEffect(() => {
    if (!hasRunning) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [hasRunning])

  async function handleSubmit(event) {
    event.preventDefault()
    const submittedForm = form
    const startedInConversation = conversationId
    const token = {}
    activeStreamRef.current = token
    const isActive = () => activeStreamRef.current === token

    const tempId = `pending-${Date.now()}`
    let messageId = tempId
    let started = false
    const updateAssistant = (change) =>
      setMessages((prev) => prev.map((message) => (message.id === messageId ? change(message) : message)))

    setStreaming(true)
    setError('')
    setForm((prev) => ({ ...prev, query: '' }))
    setMessages((prev) => [
      ...prev,
      { id: `user-${tempId}`, role: 'user', content: submittedForm.query, status: 'done', drafts: [] },
      { id: tempId, role: 'assistant', content: '', status: 'running', progress: [], drafts: [] },
    ])

    try {
      await postEventStream(
        `${API_BASE_URL}/query/stream`,
        { ...submittedForm, conversation_id: startedInConversation },
        (name, data) => {
          if (!isActive()) return
          if (name === 'start') {
            started = true
            setMessages((prev) =>
              prev.map((message) => (message.id === tempId ? { ...message, id: data.message_id } : message))
            )
            messageId = data.message_id
            if (!startedInConversation) {
              ownConversationRef.current = data.conversation_id
              onConversationChange(data.conversation_id)
              onHistoryChange() // que aparezca ya en la barra lateral
            }
          } else if (name === 'agent_start') {
            updateAssistant((message) => ({ ...message, progress: [...message.progress, data] }))
          } else if (name === 'agent_end') {
            updateAssistant((message) => ({ ...message, progress: replaceStep(message.progress, data) }))
          } else if (name === 'final') {
            updateAssistant((message) => ({
              ...message,
              status: 'done',
              content: data.final_response,
              drafts: data.drafts || [],
            }))
          } else if (name === 'error') {
            updateAssistant((message) => ({ ...message, status: 'error', error: data.message }))
          }
        }
      )
    } catch (requestError) {
      if (!isActive()) return
      if (started) {
        // La consulta sigue en el servidor: el sondeo recogerá el resultado.
        setError('Se perdió la conexión. La consulta sigue en el servidor y aparecerá al terminar.')
      } else {
        updateAssistant((message) => ({ ...message, status: 'error', error: requestError.message }))
      }
    } finally {
      if (isActive()) {
        activeStreamRef.current = null
        setStreaming(false)
        onHistoryChange()
      }
    }
  }

  async function handleSendDraft(messageId, draft) {
    setSendingDraftId(draft.id)
    setError('')
    try {
      const response = await fetch(`${API_BASE_URL}/drafts/${draft.id}/send`, { method: 'POST' })
      // 409 = ya estaba enviada (p. ej. desde otra pestaña): se marca igual.
      if (!response.ok && response.status !== 409) {
        throw new Error('No se pudo enviar la notificación')
      }
      const sentDraft = response.ok ? (await response.json()).draft : { ...draft, status: 'sent' }
      setMessages((prev) =>
        prev.map((message) =>
          message.id === messageId
            ? { ...message, drafts: message.drafts.map((d) => (d.id === draft.id ? sentDraft : d)) }
            : message
        )
      )
    } catch (sendError) {
      setError(sendError.message)
    } finally {
      setSendingDraftId(null)
    }
  }

  return (
    <div className="card chat-panel">
      <h2>Conversación</h2>
      <div className="chat-history">
        {messages.length === 0 ? (
          <p className="chat-empty">Escribe una consulta para empezar.</p>
        ) : (
          messages.map((message) => (
            <div
              key={message.id}
              className={`chat-bubble chat-bubble--${message.role === 'user' ? 'user' : 'system'}`}
            >
              {message.status === 'running' ? (
                <>
                  <ProgressSteps progress={message.progress || []} now={now} />
                  <p className="chat-running">Procesando consulta…</p>
                </>
              ) : null}

              {message.content ? <p>{message.content}</p> : null}
              {message.status === 'error' || message.status === 'interrupted' ? (
                <p className="error">{message.error}</p>
              ) : null}

              {message.role === 'assistant' && message.status !== 'running' && message.progress?.length > 0 ? (
                <details className="progress-details">
                  <summary>Ver pasos ({message.progress.length})</summary>
                  <ProgressSteps progress={message.progress} now={now} />
                </details>
              ) : null}

              {message.drafts?.length > 0 && (
                <div className="notification-drafts">
                  {message.drafts.map((draft) => (
                    <div key={draft.id} className="notification-draft">
                      <span className="notification-draft__recipient">
                        {draft.recipient_type === 'passenger' ? 'Borrador para pasajero' : 'Borrador para operador'}
                      </span>
                      <p>{draft.message}</p>
                      <button
                        type="button"
                        disabled={draft.status === 'sent' || sendingDraftId === draft.id}
                        onClick={() => handleSendDraft(message.id, draft)}
                      >
                        {draft.status === 'sent' ? 'Enviada' : 'Enviar'}
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))
        )}
        <div ref={historyEndRef} />
      </div>

      <form onSubmit={handleSubmit}>
        <label htmlFor="query">Prompt</label>
        <textarea
          id="query"
          rows="1"
          value={form.query}
          onChange={(event) => setForm({ ...form, query: event.target.value })}
        />

        <label htmlFor="optimization_criterion">Criterio de optimización</label>
        <select
          id="optimization_criterion"
          value={form.optimization_criterion}
          onChange={(event) => setForm({ ...form, optimization_criterion: event.target.value })}
        >
          {OPTIMIZATION_CRITERIA.map((criterion) => (
            <option key={criterion.value} value={criterion.value}>
              {criterion.label}
            </option>
          ))}
        </select>

        <button type="submit" disabled={streaming || !form.query.trim()}>
          {streaming ? 'Procesando...' : 'Ejecutar consulta'}
        </button>
        {error ? <p className="error">{error}</p> : null}
      </form>
    </div>
  )
}
