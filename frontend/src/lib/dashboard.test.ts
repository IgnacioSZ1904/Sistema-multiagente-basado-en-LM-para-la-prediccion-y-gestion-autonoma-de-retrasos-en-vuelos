import { describe, expect, it } from 'vitest'
import { dailyActivity, severityData } from './dashboard'

describe('severityData', () => {
  it('devuelve las cuatro severidades en orden, con 0 si faltan', () => {
    expect(severityData({ high: 2, low: 1 }).map((d) => [d.severity, d.count])).toEqual([
      ['low', 1],
      ['medium', 0],
      ['high', 2],
      ['critical', 0],
    ])
  })

  it('añade al final las severidades desconocidas', () => {
    const data = severityData({ unknown: 3 })
    expect(data.at(-1)).toEqual({ severity: 'unknown', label: 'Sin dato', count: 3 })
  })
})

describe('dailyActivity', () => {
  it('agrupa por día en orden cronológico y separa las disrupciones', () => {
    const data = dailyActivity([
      { timestamp: '2026-11-30T10:00:00', optimization_criterion: '', delay_prediction: { is_disruption: true } },
      { timestamp: '2026-11-29T09:00:00', optimization_criterion: '' },
      { timestamp: '2026-11-30T11:00:00', optimization_criterion: '', delay_prediction: { is_disruption: false } },
      { timestamp: null, optimization_criterion: '' },
    ])

    expect(data).toEqual([
      { day: '2026-11-29', label: '29/11', normal: 1, disruption: 0 },
      { day: '2026-11-30', label: '30/11', normal: 1, disruption: 1 },
    ])
  })
})
