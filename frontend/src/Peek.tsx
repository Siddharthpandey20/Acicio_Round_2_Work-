import { ArrowDown, ArrowRight, ArrowUp, X } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { Link } from 'react-router'
import { useSession, useShipment, type Row } from './api'
import { tmsStatus, useActions } from './actions'
import { Bar } from './charts'
import { Chips } from './insight'
import { ACTION, HTML_LANG, LANG, REASON, clock, dateTime, inr, since } from './labels'
import { DeskNote, StateOf, TakeOver, slotText } from './parts'
import { Said } from './trace'
import { Button, Failed, Kbd, More, Skeleton, Tag, buttonClass, cx } from './ui'

const LEVEL = { high: 'bad', medium: 'warn', low: 'neutral', none: 'neutral' } as const

export const Why = ({ p }: { p: Row['priority'] }) => (
  <ul className="space-y-1.5 text-sm">
    {p.reasons.map((r) => <li key={r.text} className="grid grid-cols-[minmax(0,1fr)_4rem_1.75rem] items-center gap-2.5"><span>{r.text}</span><Bar value={r.points} max={40} /><span className="text-ink text-right font-medium">+{r.points}</span></li>)}
  </ul>
)

/** Look at one shipment without leaving the queue. */
export function Peek({ awb, place, close, step }: { awb: string; place: string; close: () => void; step: (n: 1 | -1) => void }) {
  const { data: s, error, refetch } = useShipment(awb)
  const { run, busy } = useActions(awb)
  const me = useSession().data?.name
  const box = useRef<HTMLElement>(null)
  useEffect(() => box.current?.focus({ preventScroll: true }), [])
  const last = s?.messages.slice(-3) ?? []
  const d = s?.decisions[0]
  const r = s?.receipts[0]
  const block = 'border-line border-t px-5 py-4'
  const h = 'text-muted mb-2 text-xs font-medium'
  return (
    <aside ref={box} data-peek tabIndex={-1} aria-label={`Shipment ${awb}`} className="slide bg-card border-line-2 fixed inset-y-0 right-0 z-40 flex w-[min(26.5rem,100vw)] flex-col border-l shadow-(--shadow-pop) outline-none xl:sticky xl:top-0 xl:h-dvh xl:shadow-none">
      <header className="flex items-center gap-1 px-5 pt-3 pb-2">
        <h2 className="text-ink font-mono text-base font-medium">{awb}</h2>
        <span className="sr-only" role="status">{s ? `${s.name_masked}, ${s.needs_human?.reason ?? s.next_action}. ${place}` : ''}</span>
        <span className="ml-auto flex items-center">
          <span className="mr-1 flex gap-1 max-xl:hidden"><Kbd>J</Kbd><Kbd>K</Kbd></span>
          <Button variant="ghost" small className="px-2" aria-label="Previous shipment" title="K" onClick={() => step(-1)}><ArrowUp size={15} /></Button>
          <Button variant="ghost" small className="px-2" aria-label="Next shipment" title="J" onClick={() => step(1)}><ArrowDown size={15} /></Button>
          <Button variant="ghost" small className="-mr-2 px-2" aria-label="Close" title="Esc" onClick={close}><X size={17} /></Button>
        </span>
      </header>
      {error && !s ? <div className="p-5"><Failed error={error} retry={refetch} /></div> : !s ? <div className="space-y-3 p-5"><Skeleton className="h-20" /><Skeleton className="h-56" /></div> : (
        <>
          <div className="min-h-0 flex-1 overflow-y-auto" tabIndex={0} role="region" aria-label="Shipment summary">
            <div className="px-5 pb-4">
              <div className="flex items-center gap-2"><StateOf r={s} loud /><span className="text-muted ml-auto text-right text-sm">{tmsStatus(s)}</span></div>
              <p className="sign text-ink mt-3 text-xl">{s.needs_human ? s.needs_human.reason : s.hub_booking ? `Courier run ${slotText(s.hub_booking)}` : s.booking ? `Re-attempt ${slotText(s.booking)}` : REASON[s.reason]}</p>
              <p className="text-muted">Next: {s.next_action.charAt(0).toLowerCase() + s.next_action.slice(1)}</p>
              {s.hub_booking && <p className="text-info text-sm">{s.needs_human && `${slotText(s.hub_booking)}. `}Moved with the hub, noted by {s.hub_booking.by}. The TMS shows {s.booking ? slotText(s.booking) : 'no booking'}.</p>}
              {(s.desk_note || s.call_again_at) && <div className="bg-warn-soft text-ink mt-3 rounded-md px-3 py-2 text-sm"><DeskNote r={s} /></div>}
              <dl className="mt-3 grid grid-cols-[auto_minmax(0,1fr)] gap-x-5 gap-y-1 text-sm">
                {([['Customer', `${s.name_masked}, ${s.city} ${s.pincode}`], ['Order', `${s.item} · ${s.brand}`], ['Payment', `${inr(s.amount)} ${s.payment_mode === 'COD' ? 'cash on delivery' : 'prepaid'}`], ['Courier said', `${s.remark || REASON[s.reason]} (attempt ${s.attempt_no})`], ['Failed', since(s.attempted_at)]] as const).map(([k, v]) => <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd className="text-ink">{v}</dd></div>)}
              </dl>
            </div>
            <div className={block}>
              <h3 className={h}>Conversation, {LANG[s.language]}</h3>
              {!last.length ? <p className="text-muted">Not contacted yet</p> : (
                <div className="space-y-2">
                  {last.map((m) => <div key={m.id} className="text-sm "><Said who={m.sender} lang={HTML_LANG[s.language]}>{m.text.length > 220 ? `${m.text.slice(0, 210).trimEnd()}…` : m.text}</Said><span className={cx('text-muted mt-0.5 block text-xs', m.sender !== 'customer' && 'text-right')}>{clock(m.at)}</span></div>)}
                </div>
              )}
            </div>
            {d && <div className={block}><h3 className={h}>Last decision</h3><p className="text-ink font-medium">{d.decided}</p><p className="text-muted mb-2 text-sm">{d.reason}</p><Chips read={d.read} /></div>}
            {r && <div className={block}><h3 className={h}>TMS receipt</h3><p className="flex items-center justify-between gap-3"><span className="text-ink font-medium">{ACTION[r.kind]}{r.kind === 'reattempt' && `, ${slotText(r.requested)}`}</span><Tag tone={r.status === 'accepted' ? 'ok' : r.status === 'rejected' ? 'bad' : r.status === 'pending' ? 'warn' : 'neutral'}>{{ accepted: 'Accepted', rejected: 'Refused', pending: 'Not confirmed', superseded: 'Dropped' }[r.status]}</Tag></p>{r.resolved_at && <p className="text-muted text-sm">{dateTime(r.resolved_at)}</p>}</div>}
            {s.priority.level !== 'none' && <div className={block}><More open={!last.some((m) => m.sender === 'customer')} label={<>Priority {s.priority.score} <Tag tone={LEVEL[s.priority.level]}>{s.priority.level}</Tag></>}><Why p={s.priority} /></More></div>}
          </div>
          <footer className="border-line flex flex-wrap gap-2 border-t px-5 py-3">
            <Link to={`/shipments/${s.awb}`} className={cx(buttonClass('primary'), 'flex-1')}>Open workspace <ArrowRight size={15} /></Link>
            {!s.opted_out && !s.done && s.takeover?.by !== me && <TakeOver s={s} run={run} busy={busy} />}
          </footer>
        </>
      )}
    </aside>
  )
}
