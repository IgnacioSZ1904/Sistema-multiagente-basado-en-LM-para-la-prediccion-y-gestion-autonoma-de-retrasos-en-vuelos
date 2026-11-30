import { lazy, Suspense, useEffect, useState } from 'react'
import { ShieldAlert } from 'lucide-react'
import { getHealth, type HealthResponse } from './api/client'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { ChatPanel } from './components/ChatPanel'
import { ConversationList } from './components/ConversationList'
import { RouteExplorer } from './components/RouteExplorer'

type TabId = 'chat' | 'dashboard'

// El panel (con Recharts, la dependencia más pesada) se carga solo al abrir
// su pestaña: el chat arranca con menos JavaScript.
const DashboardPanel = lazy(() =>
  import('./components/DashboardPanel').then((module) => ({ default: module.DashboardPanel })),
)

const TABS: { id: TabId; label: string }[] = [
  { id: 'chat', label: 'Chat' },
  { id: 'dashboard', label: 'Panel de estado' },
]

// Conversación activa recordada entre recargas (evolutivo B6-streaming-historial).
const STORAGE_KEY = 'sgida.conversationId'

function readStoredConversation(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY)
  } catch {
    return null // navegación privada o almacenamiento bloqueado
  }
}

export function App() {
  const [activeTab, setActiveTab] = useState<TabId>('chat')
  const [conversationId, setConversationId] = useState<string | null>(readStoredConversation)
  const [historyVersion, setHistoryVersion] = useState(0)
  const [llmInfo, setLlmInfo] = useState<HealthResponse | null>(null)

  // Proveedor y modelo del LLM (evolutivo B13-proveedor-llm-configurable).
  useEffect(() => {
    getHealth()
      .then(setLlmInfo)
      .catch(() => setLlmInfo(null))
  }, [])

  function changeConversation(id: string | null) {
    setConversationId(id)
    try {
      if (id) localStorage.setItem(STORAGE_KEY, id)
      else localStorage.removeItem(STORAGE_KEY)
    } catch {
      // Sin localStorage la conversación funciona igual; solo no se recuerda al recargar.
    }
  }

  return (
    // Escritorio: todo cabe en la ventana y cada panel tiene su propio scroll.
    // Móvil (< lg): una sola columna y scroll normal de la página.
    <main className="mx-auto flex max-w-[1320px] flex-col gap-5 p-4 lg:h-screen lg:flex-row lg:px-6 lg:py-5">
      <div className="flex min-w-0 flex-col lg:min-h-0 lg:flex-[1.3_1_0]">
        <header className="mb-3 space-y-1">
          <p className="text-primary text-xs font-semibold tracking-widest uppercase">SGIDA</p>
          <h1 className="text-2xl font-bold tracking-tight">Gestión autónoma de retrasos aéreos</h1>
          <p className="text-muted-foreground text-sm">
            Backend multiagente
            {llmInfo?.model ? ` (${llmInfo.model} vía ${llmInfo.llm_provider === 'groq' ? 'Groq' : 'Ollama local'})` : ''}
            {' '}y panel React para operadores.
          </p>
          {llmInfo?.llm_external && (
            <Alert variant="warning" role="note" className="mt-2">
              <ShieldAlert />
              <AlertDescription>
                <span>
                  Las consultas se procesan con Groq, un servicio externo. Para uso 100 % local, configura{' '}
                  <code className="font-mono text-xs">LLM_PROVIDER=ollama</code> en el backend.
                </span>
              </AlertDescription>
            </Alert>
          )}
        </header>

        <nav className="mb-3 flex gap-2" aria-label="Secciones">
          {TABS.map((tab) => (
            <Button
              key={tab.id}
              type="button"
              size="sm"
              variant={activeTab === tab.id ? 'default' : 'outline'}
              className="rounded-full"
              aria-current={activeTab === tab.id ? 'page' : undefined}
              onClick={() => setActiveTab(tab.id)}
            >
              {tab.label}
            </Button>
          ))}
        </nav>

        <div className="flex min-h-0 flex-1">
          {activeTab === 'chat' ? (
            <div className="flex min-h-0 w-full flex-col gap-4 md:flex-row">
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
            <Suspense fallback={<p className="text-muted-foreground text-sm">Cargando panel…</p>}>
              <DashboardPanel />
            </Suspense>
          )}
        </div>
      </div>

      {activeTab === 'chat' ? <RouteExplorer /> : null}
    </main>
  )
}
