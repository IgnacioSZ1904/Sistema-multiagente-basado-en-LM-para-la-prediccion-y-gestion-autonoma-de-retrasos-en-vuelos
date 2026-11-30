/**
 * Transformaciones de datos del panel para los gráficos (evolutivo
 * B9-frontend-typescript, fase 2). Son funciones puras, separadas de los
 * componentes, para poder probarlas sin renderizar nada.
 */
import type { ActivityEntry } from '../api/client'

/** Orden fijo de severidad (ver `_compute_severity` en el agente de disrupciones). */
export const SEVERITY_ORDER = ['low', 'medium', 'high', 'critical'] as const

export const SEVERITY_LABELS: Record<string, string> = {
  low: 'Baja',
  medium: 'Media',
  high: 'Alta',
  critical: 'Crítica',
  unknown: 'Sin dato',
}

export interface SeverityDatum {
  severity: string
  label: string
  count: number
}

/**
 * Distribución de severidad en orden fijo (baja → crítica). Las severidades
 * sin propuestas aparecen con 0 para que el eje no cambie entre recargas;
 * cualquier valor desconocido va al final.
 */
export function severityData(distribution: Record<string, number>): SeverityDatum[] {
  const known: string[] = [...SEVERITY_ORDER]
  const extra = Object.keys(distribution).filter((severity) => !known.includes(severity))
  return [...known, ...extra].map((severity) => ({
    severity,
    label: SEVERITY_LABELS[severity] ?? severity,
    count: distribution[severity] ?? 0,
  }))
}

export interface DailyActivityDatum {
  day: string // AAAA-MM-DD
  label: string // DD/MM
  normal: number
  disruption: number
}

/** Consultas por día de la actividad reciente, separando las que detectaron disrupción. */
export function dailyActivity(entries: ActivityEntry[]): DailyActivityDatum[] {
  const byDay = new Map<string, DailyActivityDatum>()
  for (const entry of entries) {
    if (!entry.timestamp) continue
    const day = entry.timestamp.slice(0, 10)
    const datum = byDay.get(day) ?? { day, label: `${day.slice(8, 10)}/${day.slice(5, 7)}`, normal: 0, disruption: 0 }
    if (entry.delay_prediction?.is_disruption) datum.disruption += 1
    else datum.normal += 1
    byDay.set(day, datum)
  }
  return [...byDay.values()].sort((a, b) => a.day.localeCompare(b.day))
}
