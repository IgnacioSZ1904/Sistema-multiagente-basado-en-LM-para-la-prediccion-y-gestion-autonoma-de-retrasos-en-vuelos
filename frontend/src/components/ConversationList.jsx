import { useEffect, useState } from 'react'
import { API_BASE_URL } from '../api'

function formatDate(isoDate) {
  return new Date(isoDate).toLocaleString('es-ES', {
    day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit',
  })
}

/**
 * Barra lateral con las conversaciones anteriores (evolutivo
 * B6-streaming-historial, P5-b). `refreshKey` cambia cuando el chat
 * termina una consulta, para volver a pedir la lista.
 */
export function ConversationList({ activeId, onSelect, onNew, refreshKey }) {
  const [conversations, setConversations] = useState([])
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    fetch(`${API_BASE_URL}/conversations`)
      .then((response) => {
        if (!response.ok) throw new Error('No se pudo cargar el historial')
        return response.json()
      })
      .then((data) => {
        if (!cancelled) {
          setConversations(data)
          setError('')
        }
      })
      .catch((requestError) => !cancelled && setError(requestError.message))
    return () => {
      cancelled = true
    }
  }, [refreshKey])

  return (
    <aside className="card conversation-list">
      <button type="button" onClick={onNew}>
        Nueva conversación
      </button>
      {error ? <p className="error">{error}</p> : null}
      <ul>
        {conversations.map((conversation) => (
          <li key={conversation.id}>
            <button
              type="button"
              className={
                conversation.id === activeId ? 'conversation-item conversation-item--active' : 'conversation-item'
              }
              onClick={() => onSelect(conversation.id)}
              title={conversation.title}
            >
              <span className="conversation-item__title">{conversation.title}</span>
              <small>{formatDate(conversation.updated_at)}</small>
            </button>
          </li>
        ))}
      </ul>
      {conversations.length === 0 && !error ? <p className="chat-empty">Sin conversaciones todavía.</p> : null}
    </aside>
  )
}
