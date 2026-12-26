import type { Overview, Row, Scope } from './api'
import { SLOT, STATE, day } from './labels'
import { Status, Tag } from './ui'

export function ScopePicker({ value, onChange }: { value: Scope; onChange: (s: Scope) => void }) {
  return (
    <select aria-label="Which shipments to show" className="field h-8 w-auto text-sm" value={value} onChange={(e) => onChange(e.target.value as Scope)}>
      <option value="pilot">Pilot shipments</option>
      <option value="eval">Evaluation API traffic</option>
      <option value="demo">Public demo chats</option>
      <option value="all">Everything</option>
    </select>
  )
}

export function StateOf({ r, loud }: { r: Pick<Row, 'state' | 'takeover' | 'needs_human'>; loud?: boolean }) {
  const s = r.takeover ? { label: `With ${r.takeover.by}`, tone: 'warn' as const } : r.needs_human ? { label: 'Needs desk', tone: 'warn' as const } : (STATE[r.state] ?? { label: r.state, tone: 'neutral' as const })
  return loud ? <Tag tone={s.tone}>{s.label}</Tag> : <Status tone={s.tone}>{s.label}</Status>
}

export const slotText = (b: { date?: string; slot?: keyof typeof SLOT }) => [b.date && day(b.date), b.slot && SLOT[b.slot].toLowerCase()].filter(Boolean).join(', ')

/** Where each funnel stage opens in the queue. */
export const stages = (d: Overview, scope: Scope) => {
  const s = scope === 'pilot' ? '' : `&scope=${scope}`
  const of = (n: number, base: number) => (base ? `${Math.round((1000 * n) / base) / 10}%` : '')
  return {
    total: { key: 'total', label: 'Failed', value: d.total, note: `${d.open.toLocaleString('en-IN')} open`, to: `/queue?view=all${s}` },
    contacted: { key: 'contacted', label: 'Contacted', value: d.contacted, note: of(d.contacted, d.total), to: `/queue?view=contacted${s}` },
    replied: { key: 'replied', label: 'Replied', value: d.replied, note: `${of(d.replied, d.contacted)} replied`, to: `/queue?view=all&replied=true${s}` },
    after: [
      { key: 'resolved', label: 'Resolved', value: d.fixed, note: `${of(d.fixed, d.replied)} of replied`, to: `/queue?view=resolved${s}` },
      { key: 'booked', label: 'Slot booked', value: d.reattempts_booked, note: `${of(d.reattempts_booked, d.replied)} of replied`, to: `/queue?view=booked${s}` },
      { key: 'delivered', label: 'Delivered', value: d.delivered, note: d.delivered ? `${of(d.delivered, d.replied)} of replied` : 'None reported', to: `/queue?view=delivered${s}` },
    ],
  }
}
