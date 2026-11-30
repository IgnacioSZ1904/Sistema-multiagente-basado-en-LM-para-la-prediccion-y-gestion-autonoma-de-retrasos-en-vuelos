import { useEffect, useState } from 'react'
import { getDashboard, type DashboardResponse } from '../api/client'
import { MessageSquare, RefreshCw, Send, TriangleAlert } from 'lucide-react'
import { dailyActivity, SEVERITY_LABELS, severityData } from '../lib/dashboard'
import { errorMessage } from '../lib/errors'
import { DailyActivityChart, SeverityChart } from './DashboardCharts'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { cn } from '@/lib/utils'

function formatTimestamp(timestamp: string | null | undefined): string {
  if (!timestamp) return ''
  return new Date(timestamp).toLocaleString('es-ES', {
    day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit',
  })
}

export function DashboardPanel() {
  const [dashboard, setDashboard] = useState<DashboardResponse | null>(null)
  const [error, setError] = useState('')
  // Empieza en `true`: la primera carga arranca al montar el componente.
  const [loading, setLoading] = useState(true)
  // Cambia al pulsar «Actualizar» para que el efecto vuelva a pedir el panel.
  const [reloadKey, setReloadKey] = useState(0)

  // Los setState van en los callbacks de la promesa, no en el cuerpo del
  // efecto (regla react-hooks/set-state-in-effect). `cancelled` evita
  // actualizar un componente ya desmontado.
  useEffect(() => {
    let cancelled = false
    getDashboard()
      .then((data) => {
        if (cancelled) return
        setDashboard(data)
        setError('')
      })
      .catch((requestError: unknown) => {
        if (!cancelled) setError(errorMessage(requestError))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [reloadKey])

  function refresh() {
    setLoading(true)
    setReloadKey((key) => key + 1)
  }

  const metrics = dashboard?.metrics
  const recentActivity = dashboard?.recent_activity ?? []
  const notifications = dashboard?.notifications ?? []
  const severities = severityData(metrics?.severity_distribution ?? {})
  const hasProposals = severities.some((datum) => datum.count > 0)
  const daily = dailyActivity(recentActivity)

  const kpis = [
    { label: 'Consultas procesadas', value: metrics?.total_queries ?? 0, icon: MessageSquare },
    { label: 'Disrupciones detectadas', value: metrics?.total_disruptions ?? 0, icon: TriangleAlert },
    { label: 'Notificaciones enviadas', value: notifications.length, icon: Send },
  ]

  return (
    <section className="grid w-full content-start gap-4 lg:min-h-0 lg:overflow-y-auto lg:pr-1">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">Métricas globales</h2>
        <Button type="button" variant="outline" size="sm" onClick={refresh} disabled={loading}>
          <RefreshCw className={cn(loading && 'animate-spin')} />
          {loading ? 'Actualizando...' : 'Actualizar'}
        </Button>
      </div>
      {error ? <p className="text-destructive text-sm">{error}</p> : null}

      <div className="grid gap-3 sm:grid-cols-3">
        {kpis.map(({ label, value, icon: Icon }) => (
          <Card key={label} className="gap-1 py-4">
            <CardContent className="flex items-center justify-between">
              <div>
                <p className="text-muted-foreground text-sm">{label}</p>
                <p className="text-3xl font-bold tabular-nums">{value}</p>
              </div>
              <Icon className="text-muted-foreground size-5" aria-hidden="true" />
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <Card className="gap-2">
          <CardHeader>
            <CardTitle>Distribución de severidad</CardTitle>
            <CardDescription>Propuestas del agente de disrupciones.</CardDescription>
          </CardHeader>
          <CardContent>
            {hasProposals ? (
              <SeverityChart data={severities} />
            ) : (
              <p className="text-muted-foreground text-sm">Todavía no hay propuestas.</p>
            )}
          </CardContent>
        </Card>

        <Card className="gap-2">
          <CardHeader>
            <CardTitle>Consultas por día</CardTitle>
            <CardDescription>Últimas {recentActivity.length} consultas.</CardDescription>
          </CardHeader>
          <CardContent>
            {daily.length > 0 ? (
              <DailyActivityChart data={daily} />
            ) : (
              <p className="text-muted-foreground text-sm">Todavía no hay actividad.</p>
            )}
          </CardContent>
        </Card>
      </div>

      <Card className="gap-3">
        <CardHeader>
          <CardTitle>Actividad reciente</CardTitle>
          <CardDescription>Consultas terminadas, guardadas en el historial del backend.</CardDescription>
        </CardHeader>
        <CardContent>
          {recentActivity.length === 0 ? (
            <p className="text-muted-foreground text-sm">Todavía no se ha procesado ninguna consulta.</p>
          ) : (
            <ul className="space-y-2">
              {recentActivity.map((entry, index) => (
                <li
                  key={`${entry.timestamp}-${index}`}
                  className={cn(
                    'space-y-1 rounded-lg border p-3 text-sm',
                    entry.delay_prediction?.is_disruption
                      ? 'border-destructive/40 bg-destructive/5'
                      : 'bg-muted/50',
                  )}
                >
                  <div className="text-muted-foreground flex items-center justify-between gap-2 text-xs">
                    <span>{formatTimestamp(entry.timestamp)}</span>
                    {entry.delay_prediction?.is_disruption ? (
                      <Badge variant="destructive">
                        <TriangleAlert />
                        Vuelo en riesgo
                      </Badge>
                    ) : null}
                  </div>
                  <p>{entry.query}</p>
                  {entry.disruption_proposal ? (
                    <p className="text-muted-foreground">
                      Severidad{' '}
                      {(SEVERITY_LABELS[entry.disruption_proposal.severity] ?? entry.disruption_proposal.severity).toLowerCase()}
                      {entry.disruption_proposal.actions[0] ? ` — ${entry.disruption_proposal.actions[0]}` : ''}
                    </p>
                  ) : null}
                  {entry.error ? <p className="text-destructive">{entry.error}</p> : null}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </section>
  )
}
