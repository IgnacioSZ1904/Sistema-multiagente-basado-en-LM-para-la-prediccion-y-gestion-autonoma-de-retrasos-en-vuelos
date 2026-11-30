/**
 * Gráficos del panel con Recharts (evolutivo B9-frontend-typescript, fase 2).
 *
 * Colores validados con la guía de visualización:
 * - Severidad: colores de estado (bueno → crítico), con el nombre en el eje,
 *   así que el color nunca es la única pista.
 * - Actividad: dos series categóricas (azul / naranja), con leyenda y tooltip.
 */
import { Bar, BarChart, CartesianGrid, Cell, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { DailyActivityDatum, SeverityDatum } from '../lib/dashboard'

const SEVERITY_COLORS: Record<string, string> = {
  low: 'var(--status-good)',
  medium: 'var(--status-warning)',
  high: 'var(--status-serious)',
  critical: 'var(--status-critical)',
}

const AXIS_TICK = { fill: 'var(--muted-foreground)', fontSize: 12 }
const TOOLTIP_STYLE = {
  borderRadius: 8,
  border: '1px solid var(--border)',
  fontSize: 12,
  color: 'var(--foreground)',
}

export function SeverityChart({ data }: { data: SeverityDatum[] }) {
  return (
    <ResponsiveContainer width="100%" height={200}>
      <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
        <CartesianGrid vertical={false} stroke="var(--border)" />
        <XAxis dataKey="label" tickLine={false} axisLine={false} tick={AXIS_TICK} />
        <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={AXIS_TICK} />
        <Tooltip
          cursor={{ fill: 'var(--muted)' }}
          contentStyle={TOOLTIP_STYLE}
          formatter={(value) => [value, 'Propuestas']}
        />
        <Bar dataKey="count" name="Propuestas" radius={[4, 4, 0, 0]} maxBarSize={48}>
          {data.map((datum) => (
            <Cell key={datum.severity} fill={SEVERITY_COLORS[datum.severity] ?? 'var(--muted-foreground)'} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  )
}

export function DailyActivityChart({ data }: { data: DailyActivityDatum[] }) {
  return (
    <ResponsiveContainer width="100%" height={200}>
      <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
        <CartesianGrid vertical={false} stroke="var(--border)" />
        <XAxis dataKey="label" tickLine={false} axisLine={false} tick={AXIS_TICK} />
        <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={AXIS_TICK} />
        <Tooltip cursor={{ fill: 'var(--muted)' }} contentStyle={TOOLTIP_STYLE} />
        {/* El texto de la leyenda va en color de texto; el punto de color identifica la serie. */}
        <Legend
          iconType="circle"
          iconSize={8}
          wrapperStyle={{ fontSize: 12 }}
          formatter={(value: string) => <span style={{ color: 'var(--foreground)' }}>{value}</span>}
        />
        {/* Apiladas; el borde del color de la tarjeta deja 2 px de separación entre segmentos. */}
        <Bar dataKey="normal" name="Sin disrupción" stackId="day" fill="var(--chart-1)" stroke="var(--card)" strokeWidth={2} maxBarSize={48} />
        <Bar
          dataKey="disruption"
          name="Con disrupción"
          stackId="day"
          fill="var(--chart-2)"
          stroke="var(--card)"
          strokeWidth={2}
          radius={[4, 4, 0, 0]}
          maxBarSize={48}
        />
      </BarChart>
    </ResponsiveContainer>
  )
}
