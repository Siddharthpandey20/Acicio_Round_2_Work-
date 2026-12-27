import { Hand, UserRound } from 'lucide-react'
import { useState } from 'react'
import type { Run } from './actions'
import { useSession, type Overview, type Row, type Scope } from './api'
import { SLOT, STANDING, STATE, dateTime, day } from './labels'
import { Button, Dialog, Status, Tag } from './ui'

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

type Standing = Pick<Row, 'status' | 'state' | 'takeover' | 'needs_human' | 'dispute_open'>

export const standing = (r: Pick<Row, 'status' | 'state' | 'needs_human'>) =>
  r.status === 'desk' && !r.needs_human ? { label: 'With desk', tone: 'warn' as const }
    : r.status === 'talking' ? (STATE[r.state] ?? { label: r.state, tone: 'neutral' as const }) : STANDING[r.status]

/** The state, who has the case, and an open dispute. The owner never replaces the state. */
export function StateOf({ r, loud }: { r: Standing; loud?: boolean }) {
  const me = useSession().data?.name
  const s = standing(r)
  return (
    <span className="inline-flex max-w-full min-w-0 items-center gap-1.5">
      {loud ? <Tag tone={s.tone}>{s.label}</Tag> : <Status tone={s.tone}>{s.label}</Status>}
      {r.takeover && <span title={`${r.takeover.by} has this conversation`} className="border-line-2 text-ink inline-flex min-w-0 items-center gap-1 rounded border px-1 py-px text-xs font-medium"><UserRound size={11} className="shrink-0" aria-hidden="true" /><span className="sr-only">Owner: </span><span className="max-w-24 truncate">{r.takeover.by === me ? 'You' : r.takeover.by}</span></span>}
      {r.dispute_open && <span title="Dispute open" className="shrink-0"><Tag tone="warn">{loud ? 'Dispute open' : 'Dispute'}</Tag></span>}
    </span>
  )
}

/** Take a conversation. From a colleague it asks once more, because that person can no longer reply. */
export function TakeOver({ s, run, busy, small, variant, onDone, children }: { s: Pick<Row, 'takeover'>; run: Run; busy: boolean; small?: boolean; variant?: 'primary'; onDone?: () => void; children?: string }) {
  const [asking, setAsking] = useState(false)
  const by = s.takeover?.by
  const take = () => run('takeover', by ? { from: by } : {}, 'You have this conversation. The agent is paused.').then(() => { setAsking(false); onDone?.() }, () => setAsking(false))
  return (
    <>
      <Button data-takeover small={small} variant={variant} busy={busy} aria-keyshortcuts="T" onClick={() => (by ? setAsking(true) : take())}><Hand size={small ? 14 : 15} /> {by ? `Take over from ${by}` : (children ?? 'Take over')}</Button>
      {asking && by && (
        <Dialog title={`Take over from ${by}?`} onClose={() => setAsking(false)}>
          <p>{by} has had this conversation since {dateTime(s.takeover!.at)}. After this only you can reply. The timeline keeps both names.</p>
          <div className="mt-4 flex justify-end gap-2"><Button onClick={() => setAsking(false)}>Cancel</Button><Button variant="primary" busy={busy} onClick={take}>Take over</Button></div>
        </Dialog>
      )}
    </>
  )
}

export const slotText = (b: { date?: string; slot?: keyof typeof SLOT }) => [b.date && day(b.date), b.slot && SLOT[b.slot].toLowerCase()].filter(Boolean).join(', ')

/** The run the hub agreed to. A person noted it, so it never reads as confirmed by the TMS. */
export const hubText = (h: NonNullable<Row['hub_booking']>) => `${slotText(h)}. Moved with the hub, noted by ${h.by}`
/** The day the courier comes now: the hub's word if there is one, else the booking in the TMS. */
export const courierRun = (r: Pick<Row, 'booking' | 'hub_booking'>) => r.hub_booking ?? r.booking

export const SOURCE: Record<Row['source'], string> = { ops: 'Pilot', replay: 'Pilot', eval: 'Evaluation', demo: 'Demo chat' }

/** What a colleague left behind, and when to call again. */
export const DeskNote = ({ r }: { r: Pick<Row, 'desk_note' | 'call_again_at'> }) => (r.desk_note || r.call_again_at) && (
  <span className="block break-words">{r.call_again_at && <span className="font-medium">Call again {dateTime(r.call_again_at)}. </span>}{r.desk_note && <>“{r.desk_note.text}” <span className="text-muted whitespace-nowrap">{r.desk_note.by}, {dateTime(r.desk_note.at)}</span></>}</span>
)

/** Where each funnel stage opens in the queue. */
export const stages = (d: Overview, scope: Scope) => {
  const s = scope === 'pilot' ? '' : `&scope=${scope}`
  const of = (n: number, base: number) => (base ? `${Math.round((1000 * n) / base) / 10}%` : '')
  return {
    total: { key: 'total', label: 'Failed', value: d.total, note: `${d.open.toLocaleString('en-IN')} open`, to: `/queue?view=all${s}` },
    contacted: { key: 'contacted', label: 'Contacted', value: d.contacted, note: of(d.contacted, d.total), to: `/queue?view=contacted${s}` },
    replied: { key: 'replied', label: 'Replied', value: d.replied, note: `${of(d.replied, d.contacted)} replied`, to: `/queue?view=all&replied=true${s}` },
    after: [
      { key: 'changed', label: 'Accepted', value: d.accepted, note: `${of(d.accepted, d.replied)} of replied`, to: `/queue?view=changed${s}` },
      { key: 'booked', label: 'Slot booked', value: d.reattempts_booked, note: `${of(d.reattempts_booked, d.replied)} of replied`, to: `/queue?view=booked${s}` },
      { key: 'delivered', label: 'Delivered', value: d.delivered, note: d.delivered ? `${of(d.delivered, d.replied)} of replied` : 'None reported', to: `/queue?view=delivered${s}` },
    ],
  }
}
