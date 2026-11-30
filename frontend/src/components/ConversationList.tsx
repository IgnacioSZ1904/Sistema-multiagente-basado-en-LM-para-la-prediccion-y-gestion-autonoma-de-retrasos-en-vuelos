import { useEffect, useState } from 'react'
import { listConversations, type ConversationSummary } from '../api/client'
import { Plus } from 'lucide-react'
import { errorMessage } from '../lib/errors'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { cn } from '@/lib/utils'

function formatDate(isoDate: string): string {
  return new Date(isoDate).toLocaleString('es-ES', {
    day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit',
  })
}

/**
 * Barra lateral con las conversaciones anteriores (evolutivo
 * B6-streaming-historial, P5-b). `refreshKey` cambia cuando el chat
 * termina una consulta, para volver a pedir la lista.
 */
interface ConversationListProps {
  activeId: string | null
  onSelect: (id: string) => void
  onNew: () => void
  refreshKey: number
}

export function ConversationList({ activeId, onSelect, onNew, refreshKey }: ConversationListProps) {
  const [conversations, setConversations] = useState<ConversationSummary[]>([])
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    listConversations()
      .then((data) => {
        if (!cancelled) {
          setConversations(data)
          setError('')
        }
      })
      .catch((requestError: unknown) => {
        if (!cancelled) setError(errorMessage(requestError))
      })
    return () => {
      cancelled = true
    }
  }, [refreshKey])

  return (
    <Card className="gap-3 py-4 md:w-56 md:shrink-0 lg:min-h-0">
      <CardContent className="px-3">
        <Button type="button" className="w-full" onClick={onNew}>
          <Plus />
          Nueva conversación
        </Button>
      </CardContent>
      {error ? <p className="text-destructive px-4 text-sm">{error}</p> : null}
      <ul className="flex max-h-60 flex-col gap-1 overflow-y-auto px-3 md:max-h-none md:flex-1">
        {conversations.map((conversation) => (
          <li key={conversation.id}>
            <button
              type="button"
              className={cn(
                'hover:bg-accent flex w-full cursor-pointer flex-col items-start gap-0.5 rounded-md px-3 py-2 text-left transition-colors',
                conversation.id === activeId && 'bg-accent',
              )}
              aria-current={conversation.id === activeId ? 'true' : undefined}
              onClick={() => onSelect(conversation.id)}
              title={conversation.title}
            >
              <span className="w-full truncate text-sm font-medium">{conversation.title}</span>
              <small className="text-muted-foreground text-xs">{formatDate(conversation.updated_at)}</small>
            </button>
          </li>
        ))}
      </ul>
      {conversations.length === 0 && !error ? (
        <p className="text-muted-foreground px-4 text-sm">Sin conversaciones todavía.</p>
      ) : null}
    </Card>
  )
}
