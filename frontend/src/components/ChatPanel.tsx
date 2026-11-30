import { useEffect, useRef, useState, type FormEvent } from 'react'
import {
  getConversation,
  queryStreamUrl,
  sendDraft,
  ApiError,
  type DraftOut,
  type MessageOut,
  type ProgressStep,
} from '../api/client'
import { Check, CheckCircle2, Loader2, Mail, Send } from 'lucide-react'
import { errorMessage } from '../lib/errors'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardHeader, CardTitle } from '@/components/ui/card'
import { NativeSelect } from '@/components/ui/native-select'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'
import { postEventStream } from '../lib/sse'

type OptimizationCriterion = 'min_passengers' | 'min_cost'

interface ChatForm {
  query: string
  optimization_criterion: OptimizationCriterion
}

/**
 * Mensaje tal como lo pinta el chat. Es un `MessageOut` del backend, salvo
 * que mientras llega el evento `start` el id es temporal (texto) y faltan
 * los campos que solo pone el servidor.
 */
type ChatMessage = Pick<MessageOut, 'role' | 'content' | 'status' | 'progress' | 'drafts'> & {
  id: number | string
  error?: string | null
}

const initialForm: ChatForm = {
  query: '¿Qué aeropuertos tienen más retrasos?',
  optimization_criterion: 'min_passengers',
}

const OPTIMIZATION_CRITERIA: { value: OptimizationCriterion; label: string }[] = [
  { value: 'min_passengers', label: 'Minimizar pasajeros afectados' },
  { value: 'min_cost', label: 'Minimizar coste operativo' },
]

// Cada cuánto se vuelve a pedir una conversación con una consulta en curso
// que no estamos siguiendo por streaming (p. ej. tras recargar la página).
const POLL_MS = 10000

function formatElapsed(ms: number): string {
  const totalSeconds = Math.max(0, Math.floor(ms / 1000))
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = String(totalSeconds % 60).padStart(2, '0')
  return `${minutes}:${seconds}`
}


/** Sustituye el último paso del mismo agente (el que estaba «en curso») o lo añade. */
function replaceStep(progress: ProgressStep[], step: ProgressStep): ProgressStep[] {
  const index = progress.map((candidate) => candidate.agent).lastIndexOf(step.agent)
  if (index === -1) return [...progress, step]
  return progress.map((candidate, i) => (i === index ? step : candidate))
}

function ProgressSteps({ progress, now }: { progress: ProgressStep[]; now: number }) {
  return (
    <ul className="space-y-1.5 text-sm">
      {progress.map((step, index) => (
        <li key={`${step.agent}-${index}`} className="flex items-start gap-2">
          {step.status === 'done' ? (
            <CheckCircle2 className="text-status-good mt-0.5 size-4 shrink-0" aria-label="Terminado" />
          ) : (
            <Loader2 className="text-primary mt-0.5 size-4 shrink-0 animate-spin" aria-label="En curso" />
          )}
          <span>
            <strong className="font-medium">{step.label}</strong>
            <span className="text-muted-foreground">
              {step.status === 'done'
                ? `: ${step.summary ?? ''} (${formatElapsed(step.elapsed_ms ?? 0)})`
                : ` trabajando… ${step.started_at ? formatElapsed(now - new Date(step.started_at).getTime()) : ''}`}
            </span>
          </span>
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
interface ChatPanelProps {
  conversationId: string | null
  onConversationChange: (id: string | null) => void
  onHistoryChange: () => void
}

export function ChatPanel({ conversationId, onConversationChange, onHistoryChange }: ChatPanelProps) {
  const [form, setForm] = useState<ChatForm>(initialForm)
  const [streaming, setStreaming] = useState(false)
  const [error, setError] = useState('')
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [sendingDraftId, setSendingDraftId] = useState<number | null>(null)
  const [now, setNow] = useState(() => Date.now())

  // Conversación que acaba de crear nuestra propia consulta: sus mensajes ya
  // están en pantalla, así que no hay que recargarla del servidor.
  const ownConversationRef = useRef<string | null>(null)
  // Consulta que estamos siguiendo. Si el usuario cambia de conversación, se
  // ignoran sus eventos (el backend la termina y la guarda igualmente).
  const activeStreamRef = useRef<object | null>(null)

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
    getConversation(conversationId)
      .then((conversation) => {
        if (cancelled) return
        if (conversation) setMessages(conversation.messages)
        else onConversationChange(null) // se borró la base de datos: empezar de cero
      })
      .catch((requestError: unknown) => {
        if (!cancelled) setError(errorMessage(requestError))
      })
    return () => {
      cancelled = true
    }
  }, [conversationId]) // eslint-disable-line react-hooks/exhaustive-deps

  const hasRunning = messages.some((message) => message.status === 'running')

  // Bajar al último mensaje cuando cambia la conversación o llega progreso.
  const historyEndRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    historyEndRef.current?.scrollIntoView({ block: 'end' })
  }, [messages])

  // Sondeo de consultas en curso que no seguimos por streaming.
  useEffect(() => {
    if (streaming || !hasRunning || !conversationId) return
    const timer = setTimeout(async () => {
      try {
        const conversation = await getConversation(conversationId)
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

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const submittedForm = form
    const startedInConversation = conversationId
    const token = {}
    activeStreamRef.current = token
    const isActive = () => activeStreamRef.current === token

    const tempId = `pending-${Date.now()}`
    let messageId: number | string = tempId
    let started = false
    const updateAssistant = (change: (message: ChatMessage) => ChatMessage) =>
      setMessages((prev) => prev.map((message) => (message.id === messageId ? change(message) : message)))

    setStreaming(true)
    setError('')
    setForm((prev) => ({ ...prev, query: '' }))
    setMessages((prev) => [
      ...prev,
      { id: `user-${tempId}`, role: 'user', content: submittedForm.query, status: 'done', progress: [], drafts: [] },
      { id: tempId, role: 'assistant', content: '', status: 'running', progress: [], drafts: [] },
    ])

    try {
      await postEventStream(
        queryStreamUrl(),
        { ...submittedForm, conversation_id: startedInConversation },
        ({ event, data }) => {
          if (!isActive()) return
          // `switch` sobre la unión discriminada: en cada `case`, TypeScript
          // sabe la forma exacta de `data`.
          switch (event) {
            case 'start': {
              started = true
              const newId = data.message_id
              setMessages((prev) =>
                prev.map((message) => (message.id === tempId ? { ...message, id: newId } : message)),
              )
              messageId = newId
              if (!startedInConversation) {
                ownConversationRef.current = data.conversation_id
                onConversationChange(data.conversation_id)
                onHistoryChange() // que aparezca ya en la barra lateral
              }
              break
            }
            case 'agent_start':
              updateAssistant((message) => ({ ...message, progress: [...message.progress, data] }))
              break
            case 'agent_end':
              updateAssistant((message) => ({ ...message, progress: replaceStep(message.progress, data) }))
              break
            case 'final':
              updateAssistant((message) => ({
                ...message,
                status: 'done',
                content: data.final_response,
                drafts: data.drafts,
              }))
              break
            case 'error':
              updateAssistant((message) => ({ ...message, status: 'error', error: data.message }))
              break
            case 'ping':
              break
          }
        },
      )
    } catch (requestError) {
      if (!isActive()) return
      if (started) {
        // La consulta sigue en el servidor: el sondeo recogerá el resultado.
        setError('Se perdió la conexión. La consulta sigue en el servidor y aparecerá al terminar.')
      } else {
        updateAssistant((message) => ({ ...message, status: 'error', error: errorMessage(requestError) }))
      }
    } finally {
      if (isActive()) {
        activeStreamRef.current = null
        setStreaming(false)
        onHistoryChange()
      }
    }
  }

  async function handleSendDraft(messageId: number | string, draft: DraftOut) {
    setSendingDraftId(draft.id)
    setError('')
    try {
      let sentDraft: DraftOut
      try {
        sentDraft = (await sendDraft(draft.id)).draft
      } catch (sendError) {
        // 409 = ya estaba enviada (p. ej. desde otra pestaña): se marca igual.
        if (!(sendError instanceof ApiError && sendError.status === 409)) throw sendError
        sentDraft = { ...draft, status: 'sent' }
      }
      setMessages((prev) =>
        prev.map((message) =>
          message.id === messageId
            ? { ...message, drafts: message.drafts.map((d) => (d.id === draft.id ? sentDraft : d)) }
            : message
        )
      )
    } catch (sendError) {
      setError(errorMessage(sendError))
    } finally {
      setSendingDraftId(null)
    }
  }

  return (
    <Card className="min-w-0 flex-1 gap-3 py-4 lg:min-h-0">
      <CardHeader className="px-4">
        <CardTitle>Conversación</CardTitle>
      </CardHeader>

      <div className="flex max-h-[60vh] min-h-40 flex-col gap-3 overflow-y-auto px-4 lg:max-h-none lg:flex-1">
        {messages.length === 0 ? (
          <p className="text-muted-foreground text-sm">Escribe una consulta para empezar.</p>
        ) : (
          messages.map((message) => (
            <div
              key={message.id}
              className={cn(
                'max-w-[92%] space-y-2 rounded-xl px-4 py-3 text-sm',
                message.role === 'user' ? 'bg-accent self-end' : 'bg-muted self-start',
              )}
            >
              {message.status === 'running' ? (
                <>
                  <ProgressSteps progress={message.progress} now={now} />
                  <p className="text-muted-foreground italic">Procesando consulta…</p>
                </>
              ) : null}

              {message.content ? <p className="leading-relaxed whitespace-pre-wrap">{message.content}</p> : null}
              {message.status === 'error' || message.status === 'interrupted' ? (
                <p className="text-destructive">{message.error}</p>
              ) : null}

              {message.role === 'assistant' && message.status !== 'running' && message.progress.length > 0 ? (
                <details className="text-muted-foreground">
                  <summary className="cursor-pointer text-xs">Ver pasos ({message.progress.length})</summary>
                  <div className="mt-2">
                    <ProgressSteps progress={message.progress} now={now} />
                  </div>
                </details>
              ) : null}

              {message.drafts.length > 0 && (
                <div className="space-y-2">
                  {message.drafts.map((draft) => (
                    <div key={draft.id} className="border-primary/20 bg-primary/5 space-y-2 rounded-lg border p-3">
                      <Badge variant="secondary" className="text-primary">
                        <Mail />
                        {draft.recipient_type === 'passenger' ? 'Borrador para pasajero' : 'Borrador para operador'}
                      </Badge>
                      <p className="whitespace-pre-wrap">{draft.message}</p>
                      <Button
                        type="button"
                        size="sm"
                        variant={draft.status === 'sent' ? 'secondary' : 'default'}
                        disabled={draft.status === 'sent' || sendingDraftId === draft.id}
                        onClick={() => void handleSendDraft(message.id, draft)}
                      >
                        {draft.status === 'sent' ? <Check /> : <Send />}
                        {draft.status === 'sent' ? 'Enviada' : 'Enviar'}
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))
        )}
        <div ref={historyEndRef} />
      </div>

      <form onSubmit={(event) => void handleSubmit(event)} className="grid gap-2 border-t px-4 pt-3">
        <label htmlFor="query" className="text-sm font-medium">
          Prompt
        </label>
        <Textarea
          id="query"
          rows={2}
          className="min-h-0 resize-none"
          value={form.query}
          onChange={(event) => setForm({ ...form, query: event.target.value })}
        />

        <div className="grid items-end gap-2 sm:grid-cols-[1fr_auto]">
          <div className="grid gap-1.5">
            <label htmlFor="optimization_criterion" className="text-sm font-medium">
              Criterio de optimización
            </label>
            <NativeSelect
              id="optimization_criterion"
              value={form.optimization_criterion}
              onChange={(event) =>
                setForm({ ...form, optimization_criterion: event.target.value as OptimizationCriterion })
              }
            >
              {OPTIMIZATION_CRITERIA.map((criterion) => (
                <option key={criterion.value} value={criterion.value}>
                  {criterion.label}
                </option>
              ))}
            </NativeSelect>
          </div>

          <Button type="submit" disabled={streaming || !form.query.trim()}>
            {streaming ? <Loader2 className="animate-spin" /> : <Send />}
            {streaming ? 'Procesando...' : 'Ejecutar consulta'}
          </Button>
        </div>
        {error ? <p className="text-destructive text-sm">{error}</p> : null}
      </form>
    </Card>
  )
}
