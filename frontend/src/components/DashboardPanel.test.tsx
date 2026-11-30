import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { DashboardResponse } from '../api/client'
import { DashboardPanel } from './DashboardPanel'

const dashboard: DashboardResponse = {
  metrics: { total_queries: 4, total_disruptions: 1, severity_distribution: { high: 1 } },
  recent_activity: [
    {
      timestamp: '2026-11-30T10:00:00',
      query: '¿Se retrasará el vuelo AA100?',
      optimization_criterion: 'min_passengers',
      delay_prediction: { is_disruption: true, disruption_probability: 0.42 },
      disruption_proposal: { severity: 'high', actions: ['Reasignar tripulación'] },
    },
  ],
  notifications: [],
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('DashboardPanel', () => {
  it('muestra métricas y marca la actividad en riesgo', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(dashboard))))

    render(<DashboardPanel />)

    expect(await screen.findByText('¿Se retrasará el vuelo AA100?')).toBeInTheDocument()
    expect(screen.getByText('Vuelo en riesgo')).toBeInTheDocument()
    expect(screen.getByText(/Severidad alta — Reasignar tripulación/)).toBeInTheDocument()
    expect(screen.getByText('4')).toBeInTheDocument()
  })

  it('muestra el error si el backend no responde', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 500 })))

    render(<DashboardPanel />)

    expect(await screen.findByText('No se pudo cargar el panel de estado')).toBeInTheDocument()
  })
})
