import { useState } from 'react'
import { ChatPanel } from './components/ChatPanel'
import { ConversationList } from './components/ConversationList'
import { DashboardPanel } from './components/DashboardPanel'
import { RouteExplorer } from './components/RouteExplorer'

const TABS = [
  { id: 'chat', label: 'Chat' },
  { id: 'dashboard', label: 'Panel de estado' },
]

// Conversación activa recordada entre recargas (evolutivo B6-streaming-historial).
const STORAGE_KEY = 'sgida.conversationId'

function readStoredConversation() {
  try {
    return localStorage.getItem(STORAGE_KEY)
  } catch {
    return null // navegación privada o almacenamiento bloqueado
  }
}

export function App() {
  const [activeTab, setActiveTab] = useState('chat')
  const [conversationId, setConversationId] = useState(readStoredConversation)
  const [historyVersion, setHistoryVersion] = useState(0)

  function changeConversation(id) {
    setConversationId(id)
    try {
      if (id) localStorage.setItem(STORAGE_KEY, id)
      else localStorage.removeItem(STORAGE_KEY)
    } catch {
      // Sin localStorage la conversación funciona igual; solo no se recuerda al recargar.
    }
  }

  return (
    <main className="layout">
      <div className="main-column">
        <section className="hero">
          <p className="eyebrow">SGIDA</p>
          <h1>Gestión autónoma de retrasos aéreos</h1>
          <p className="description">
            Backend multiagente con Ollama local y panel React para operadores.
          </p>
        </section>

        <nav className="tabs">
          {TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              className={activeTab === tab.id ? 'tab tab--active' : 'tab'}
              onClick={() => setActiveTab(tab.id)}
            >
              {tab.label}
            </button>
          ))}
        </nav>

        <div className="panel-area">
          {activeTab === 'chat' ? (
            <div className="chat-layout">
              <ConversationList
                activeId={conversationId}
                onSelect={changeConversation}
                onNew={() => changeConversation(null)}
                refreshKey={historyVersion}
              />
              <ChatPanel
                conversationId={conversationId}
                onConversationChange={changeConversation}
                onHistoryChange={() => setHistoryVersion((version) => version + 1)}
              />
            </div>
          ) : (
            <DashboardPanel />
          )}
        </div>
      </div>

      {activeTab === 'chat' ? <RouteExplorer /> : null}
    </main>
  )
}
