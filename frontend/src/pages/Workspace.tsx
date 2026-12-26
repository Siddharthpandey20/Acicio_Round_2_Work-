import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Bot, Check, CircleAlert, Clock3, ExternalLink, Hand, Play, Send, ShieldCheck, Truck, User, UserRound } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router'
import { ApiError, api, operator, useShipment, type Message, type Shipment, type TimelineEvent } from '../api'
import { ACTION, HTML_LANG, LANG, OUTCOME, REASON, SLOT, ago, clock, dateTime, day, inr } from '../labels'
import { Button, Dialog, Empty, Failed, Section, Skeleton, Tabs, Tag, cx, useToast } from '../ui'
import { StateTag } from './Overview'

type Run = (path: string, body?: object, done?: string) => Promise<unknown>

function useActions(awb: string) {
  const queries = useQueryClient()
  const toast = useToast()
  const m = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: object }) =>
      api<Shipment | { shipment: Shipment; result: string; message: string }>(`/ops/shipments/${awb}/${path}`, { method: 'POST', body: { operator: operator.get(), ...body } }),
    onSuccess: (res) => {
      queries.setQueryData(['shipment', awb], 'shipment' in res ? res.shipment : res)
      queries.invalidateQueries({ queryKey: ['queue'] })
      queries.invalidateQueries({ queryKey: ['overview'] })
    },
  })
  const run: Run = async (path, body, done) => {
    try {
      const res = await m.mutateAsync({ path, body })
      if ('result' in res) {
        if (res.result === 'accepted') toast(done ?? 'TMS accepted the change')
        else if (res.result === 'uncertain') toast('The TMS has not confirmed yet. It will be retried automatically with the same key.', 'info')
        else if (res.result === 'conflict') toast('Not sent. A different re-attempt is already booked, and a second one would double-book the courier.', 'error')
        else toast(`The TMS refused: ${res.message}`, 'error')
      } else if (done) toast(done)
      return res
    } catch (e) {
      toast((e as Error).message, 'error')
      throw e
    }
  }
  return { run, busy: m.isPending }
}

const FIELD: Record<string, string> = { line1: 'address', landmark: 'landmark', pincode: 'pincode', bad_pincode: 'invalid pincode' }
const INTENT: Record<string, string> = {
  opt_out: 'stop messages', refuse: 'does not want it', not_ordered: 'did not order', address: 'address', change_address: 'address is wrong',
  reattempt: 'new delivery time', prepaid: 'pay online', paid_claim: 'says paid', human: 'wants a person', promise: 'wants a discount or refund',
  abuse: 'angry', off_topic: 'off topic', status: 'asks about order', amount: 'asks amount', identity: 'asks who we are', wants: 'wants it',
  no_cash: 'no cash', yes: 'yes', no: 'no', thanks: 'thanks', greeting: 'hello',
}

/** What the agent took from one customer message. */
function Reading({ e }: { e: TimelineEvent }) {
  const d = e.data as { intents?: string[]; date?: string; slot?: keyof typeof SLOT; source?: string; confidence?: number; address_fields?: string[] }
  const parts = [
    ...(d.intents ?? []).map((i) => INTENT[i] ?? i),
    ...(d.date ? [day(d.date)] : []),
    ...(d.slot ? [SLOT[d.slot].toLowerCase()] : []),
    ...(d.address_fields ?? []).map((f) => FIELD[f]),
  ]
  return (
    <p className="text-muted mt-1 max-w-[85%] text-xs">
      <span className="text-faint">Read as</span> {parts.length ? [...new Set(parts)].join(', ') : 'not understood'}
      <span className="text-faint"> · {d.source === 'llm' ? 'language model' : 'rules'}{d.confidence ? `, ${Math.round(d.confidence * 100)}%` : ''}</span>
    </p>
  )
}

function Conversation({ s, run, busy }: { s: Shipment; run: Run; busy: boolean }) {
  const [text, setText] = useState('')
  const box = useRef<HTMLDivElement>(null)
  const mine = s.takeover?.by === operator.get()
  useEffect(() => {
    box.current?.scrollTo({ top: box.current.scrollHeight })
  }, [s.messages.length])

  const reading = (m: Message, i: number) => {
    if (m.sender !== 'customer') return undefined
    const next = s.messages.slice(i + 1).find((x) => x.sender === 'customer')
    return s.timeline.find((e) => e.type === 'understood' && e.id > m.id && (!next || e.id < next.id))
  }
  const send = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!text.trim()) return
    await run('messages', { text: text.trim() }).then(() => setText(''), () => {})
  }

  return (
    <section aria-label="Conversation" className="border-line bg-card flex min-h-[30rem] flex-col rounded-lg border xl:h-[calc(100dvh-11.5rem)]">
      <header className="border-line flex flex-wrap items-center justify-between gap-2 border-b px-4 py-2.5">
        <div>
          <h2 className="text-ink font-semibold">Conversation</h2>
          <p className="text-muted text-xs">{LANG[s.language]}{!s.language_confirmed && ' (assumed until the customer writes)'}</p>
        </div>
        <div className="flex gap-2">
          <a href={`/chat/${s.conversation_id}`} target="_blank" rel="noreferrer" className="text-muted hover:text-ink inline-flex h-9 items-center gap-1.5 px-1 text-[0.8125rem]">Customer view <ExternalLink size={13} /></a>
          {s.opted_out ? null : s.takeover ? (
            mine && <Button busy={busy} onClick={() => run('release', {}, 'Automation resumed').catch(() => {})}><Play size={14} /> Resume automation</Button>
          ) : (
            <Button variant="primary" busy={busy} onClick={() => run('takeover', {}, 'You have this conversation. The agent is paused.').catch(() => {})}><Hand size={14} /> Take over</Button>
          )}
        </div>
      </header>

      <div ref={box} className="flex-1 space-y-3 overflow-y-auto px-4 py-4" tabIndex={0} role="log" aria-label="Messages">
        {!s.messages.length && (
          <Empty title="Not contacted yet" action={!s.opted_out && s.state === 'NEW' && <Button busy={busy} onClick={() => run('start', {}, 'First message sent').catch(() => {})}>Send the first message</Button>}>
            {s.opted_out ? 'This customer has opted out of messages.' : 'The agent will send the first message shortly.'}
          </Empty>
        )}
        {s.messages.map((m, i) => {
          const inbound = m.sender === 'customer'
          const read = reading(m, i)
          return (
            <div key={m.id} className={cx('flex flex-col', inbound ? 'items-start' : 'items-end')}>
              <div lang={HTML_LANG[s.language]} className={cx('max-w-[85%] rounded-lg px-3 py-2 break-words whitespace-pre-line', inbound ? 'bg-paper-2 text-ink rounded-bl-sm' : m.sender === 'human' ? 'bg-amber-soft text-ink rounded-br-sm' : 'bg-[#e4e8f0] text-ink rounded-br-sm')}>
                {m.text}
              </div>
              {read && <Reading e={read} />}
              <p className="text-faint mt-0.5 text-2xs">{inbound ? 'Customer' : m.sender === 'human' ? m.by : 'Agent'} · {clock(m.at)}</p>
            </div>
          )
        })}
      </div>

      <footer className="border-line border-t p-3">
        {s.opted_out ? (
          <p className="text-muted px-1 py-1.5">This customer said STOP. No one can message them again.</p>
        ) : mine ? (
          <form onSubmit={send} className="flex items-end gap-2">
            <textarea
              aria-label="Message to the customer" rows={2} maxLength={1000} value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form?.requestSubmit() } }}
              placeholder={`Reply in ${LANG[s.language]}. No discounts or refunds.`} className="field h-auto resize-none py-2"
            />
            <Button type="submit" variant="primary" busy={busy} disabled={!text.trim()}><Send size={14} /> Send</Button>
          </form>
        ) : (
          <p className="text-muted flex items-center gap-2 px-1 py-1.5">
            {s.takeover ? <><User size={15} /> {s.takeover.by} is handling this conversation.</> : <><Bot size={15} /> The agent is replying. Take over to write to the customer yourself.</>}
          </p>
        )}
      </footer>
    </section>
  )
}

const ACTOR = {
  customer: { icon: UserRound, label: 'Customer', color: 'text-ink bg-paper-2' },
  agent: { icon: Bot, label: 'Agent', color: 'text-ink-2 bg-[#e4e8f0]' },
  human: { icon: Hand, label: 'Desk', color: 'text-amber bg-amber-soft' },
  tms: { icon: Truck, label: 'TMS', color: 'text-teal-2 bg-teal-soft' },
  system: { icon: ShieldCheck, label: 'System', color: 'text-muted bg-paper-2' },
}

export function Timeline({ events }: { events: TimelineEvent[] }) {
  const [who, setWho] = useState<'all' | keyof typeof ACTOR>('all')
  // Internal state changes are bookkeeping: shown under Agent, left out of the overall story.
  const shown = events.filter((e) => (who === 'all' ? e.type !== 'state' : e.actor === who))
  return (
    <>
      <div className="mb-3 flex flex-wrap gap-1.5" role="group" aria-label="Filter timeline">
        {(['all', 'customer', 'agent', 'human', 'tms'] as const).map((k) => (
          <button key={k} type="button" aria-pressed={who === k} onClick={() => setWho(k)} className={cx('rounded border px-2 py-0.5 text-xs', who === k ? 'border-ink bg-ink text-white' : 'border-line-2 text-muted hover:text-ink')}>
            {k === 'all' ? 'Everything' : ACTOR[k].label}
          </button>
        ))}
      </div>
      {!shown.length && <p className="text-muted py-6 text-center">Nothing recorded yet.</p>}
      <ol className="relative">
        {shown.map((e, i) => {
          const a = ACTOR[e.actor]
          const bad = ['tms_rejected', 'tms_no_answer', 'action_conflict'].includes(e.type)
          const d = e.data as { detail?: string; attempts?: number }
          return (
            <li key={e.id} className="relative flex gap-3 pb-3.5 last:pb-0">
              {i < shown.length - 1 && <span aria-hidden="true" className="bg-line absolute top-6 bottom-0 left-[0.6875rem] w-px" />}
              <span className={cx('z-10 grid size-6 shrink-0 place-items-center rounded-full', bad ? 'bg-red-soft text-red' : a.color)}><a.icon size={13} aria-hidden="true" /></span>
              <div className="min-w-0 flex-1">
                <p className="text-ink leading-6"><span className="sr-only">{a.label}: </span>{e.title}</p>
                {d.detail && <p className="text-muted text-[0.8125rem] break-words">{d.detail}</p>}
                <p className="text-faint text-xs">{a.label} · {dateTime(e.at)}{(d.attempts ?? 1) > 1 && ` · ${d.attempts} tries`}</p>
              </div>
            </li>
          )
        })}
      </ol>
    </>
  )
}

function Writes({ s }: { s: Shipment }) {
  if (!s.actions.length) return <p className="text-muted py-6 text-center">Nothing has been written to the TMS for this shipment.</p>
  return (
    <ul className="divide-line divide-y">
      {s.actions.map((a) => (
        <li key={a.id} className="py-3 first:pt-0">
          <div className="flex items-center justify-between gap-2">
            <span className="text-ink font-medium">{ACTION[a.kind]}</span>
            {a.status === 'accepted' ? <Tag tone="teal"><Check size={12} /> Accepted</Tag> : a.status === 'rejected' ? <Tag tone="red"><CircleAlert size={12} /> Rejected</Tag> : <Tag tone="amber"><Clock3 size={12} /> Not confirmed</Tag>}
          </div>
          {a.summary && <p className="mt-0.5">{a.kind === 'reattempt' ? a.summary.replace(/^(\S+), /, (_, d) => `${day(d)}, `) : a.summary}</p>}
          {a.error && <p className="text-red mt-0.5">{a.error}</p>}
          <p className="text-faint mt-1 text-xs">
            By {a.actor === 'human' ? 'the desk' : 'the agent'} · {dateTime(a.created_at)} · {a.attempts} {a.attempts === 1 ? 'try' : 'tries'} · key <span className="font-mono">…{a.key_hint}</span>
          </p>
          {a.reconciled && <p className="text-muted mt-1 text-xs">The response was lost, so the shipment was read back and the change was already there.</p>}
        </li>
      ))}
    </ul>
  )
}

function ActionDialog({ kind, s, run, busy, onClose }: { kind: 'reattempt' | 'address' | 'prepaid' | 'rto'; s: Shipment; run: Run; busy: boolean; onClose: () => void }) {
  const [date, setDate] = useState(s.bookable[0]?.date ?? '')
  const slots = s.bookable.find((b) => b.date === date)?.slots ?? []
  const submit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const payload = Object.fromEntries(new FormData(e.currentTarget))
    await run('actions', { kind, payload }, `${ACTION[kind]} accepted by the TMS`).then(onClose, () => {})
  }
  return (
    <Dialog title={{ reattempt: 'Book a re-attempt', address: 'Correct the address', prepaid: 'Switch to prepaid', rto: 'Confirm return to origin' }[kind]} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        {kind === 'reattempt' && (
          <>
            <p className="text-muted">Only one re-attempt can be booked per failed delivery.</p>
            <label className="block"><span className="text-ink mb-1 block font-medium">Day</span>
              <select name="date" className="field" value={date} onChange={(e) => setDate(e.target.value)}>{s.bookable.map((b) => <option key={b.date} value={b.date}>{day(b.date)}</option>)}</select>
            </label>
            <label className="block"><span className="text-ink mb-1 block font-medium">Slot</span>
              <select name="slot" className="field" key={date}>{slots.map((x) => <option key={x} value={x}>{SLOT[x]}</option>)}</select>
            </label>
          </>
        )}
        {kind === 'address' && (
          <>
            <label className="block"><span className="text-ink mb-1 block font-medium">House number and street</span><input name="line1" required maxLength={200} className="field" defaultValue={s.pending?.address?.line1 ?? s.address?.line1} /></label>
            <label className="block"><span className="text-ink mb-1 block font-medium">Landmark</span><input name="landmark" maxLength={100} className="field" defaultValue={s.pending?.address?.landmark ?? s.address?.landmark ?? ''} /></label>
            <label className="block"><span className="text-ink mb-1 block font-medium">Pincode</span><input name="pincode" required inputMode="numeric" pattern="[1-9][0-9]{5}" title="6 digits" className="field" defaultValue={s.pending?.address?.pincode ?? s.address?.pincode} /></label>
            <p className="text-muted text-[0.8125rem]">The pincode is checked with the TMS before anything is saved.</p>
          </>
        )}
        {kind === 'prepaid' && <p>The TMS will send the payment link to the customer. Do not tell them payment is received until finance confirms it.</p>}
        {kind === 'rto' && (
          <>
            <p>The parcel goes back to {s.brand}. This cannot be undone.</p>
            <label className="block"><span className="text-ink mb-1 block font-medium">Reason</span><input name="reason" required maxLength={200} className="field" defaultValue="Customer refused, confirmed by desk" /></label>
          </>
        )}
        <Button type="submit" variant={kind === 'rto' ? 'danger' : 'primary'} busy={busy} className="w-full">
          {busy ? 'Waiting for the TMS…' : { reattempt: 'Book re-attempt', address: 'Save address', prepaid: 'Switch to prepaid', rto: 'Return to origin' }[kind]}
        </Button>
      </form>
    </Dialog>
  )
}

const Item = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <div className="flex justify-between gap-4 py-1.5"><dt className="text-muted shrink-0">{label}</dt><dd className="text-ink text-right break-words">{children}</dd></div>
)

function Facts({ s, run, busy }: { s: Shipment; run: Run; busy: boolean }) {
  const [dialog, setDialog] = useState<'reattempt' | 'address' | 'prepaid' | 'rto' | null>(null)
  const mine = s.takeover?.by === operator.get()
  const p = s.pending
  const returned = s.outcomes.includes('RTO_CONFIRMED')
  return (
    <div className="grid content-start gap-5 md:max-xl:grid-cols-2">
      <Section title="Customer decision" note={s.outcomes.length ? undefined : 'Nothing confirmed yet'}>
        {s.outcomes.length > 0 && (
          <ul className="mb-2 space-y-1.5">
            {s.outcomes.map((o) => (
              <li key={o} className="text-ink flex items-start gap-2 font-medium"><Check size={16} className={cx('mt-0.5 shrink-0', o === 'RTO_CONFIRMED' ? 'text-red' : 'text-teal')} />
                <span>{OUTCOME[o].label}{o === 'REATTEMPT_SCHEDULED' && s.booking && <span className="text-body block font-normal">{day(s.booking.date)}, {SLOT[s.booking.slot].toLowerCase()}. Delivery not yet reported.</span>}</span>
              </li>
            ))}
          </ul>
        )}
        {p && (
          <div className="border-amber-mark/40 bg-amber-soft/50 rounded-md border px-3 py-2">
            <p className="text-amber text-xs font-medium">{s.state === 'ACTION_PENDING' ? 'Confirmed by customer, waiting for the TMS' : s.state === 'CONFIRMING_ACTION' ? 'Waiting for the customer to say yes' : 'Collected so far'}</p>
            <ul className="text-ink mt-1 space-y-0.5">
              {p.address && <li>{[p.address.line1, p.address.landmark && `near ${p.address.landmark}`, p.address.city, p.address.pincode].filter(Boolean).join(', ')}</li>}
              {p.reattempt && <li>{[p.reattempt.date && day(p.reattempt.date), p.reattempt.slot && SLOT[p.reattempt.slot].toLowerCase()].filter(Boolean).join(', ')}</li>}
              {p.prepaid && <li>Pay online instead of cash</li>}
              {p.rto && <li>Return to seller</li>}
            </ul>
          </div>
        )}
        {mine && !s.opted_out && !returned && (
          <div className="border-line mt-3 grid grid-cols-2 gap-2 border-t pt-3">
            <Button onClick={() => setDialog('reattempt')} disabled={!!s.booking}>Book slot</Button>
            <Button onClick={() => setDialog('address')}>Fix address</Button>
            <Button onClick={() => setDialog('prepaid')} disabled={s.payment_mode !== 'COD'}>Go prepaid</Button>
            <Button variant="danger" onClick={() => setDialog('rto')} disabled={!!s.booking}>Return</Button>
          </div>
        )}
        {!mine && !s.takeover && !returned && !s.opted_out && <p className="text-muted mt-2 text-[0.8125rem]">Take over the conversation to change the shipment yourself.</p>}
      </Section>
      <Section title="Shipment">
        <dl className="divide-line divide-y">
          <Item label="Customer">{s.name_masked}<span className="text-muted block text-xs">{s.phone_masked}</span></Item>
          <Item label="Address">{[s.address?.line1, s.address?.landmark && `near ${s.address.landmark}`, s.address?.city, s.address?.pincode].filter(Boolean).join(', ')}</Item>
          <Item label="Order">{s.item}<span className="text-muted block text-xs">{s.brand}</span></Item>
          <Item label="Payment">{s.payment_mode === 'COD' ? 'Cash on delivery' : 'Prepaid, link sent by TMS'}, {inr(s.amount)}</Item>
          <Item label="Courier said">{s.remark || 'Nothing recorded'}</Item>
          <Item label="Attempt">{s.attempt_no}{s.attempted_at && `, ${dateTime(s.attempted_at)}`}</Item>
          <Item label="TMS status">{s.tms_status ? `NDR ${s.tms_status}` : 'NDR open'}</Item>
          {s.next_reminder_at && <Item label="Reminder">{dateTime(s.next_reminder_at)}</Item>}
        </dl>
      </Section>
      {dialog && <ActionDialog kind={dialog} s={s} run={run} busy={busy} onClose={() => setDialog(null)} />}
    </div>
  )
}

export function Workspace() {
  const { awb = '' } = useParams()
  const { data: s, error, isPending, refetch } = useShipment(awb)
  const { run, busy } = useActions(awb)
  const [tab, setTab] = useState<'timeline' | 'writes'>('timeline')
  const back = <Link to="/queue" className="text-muted hover:text-ink mb-3 inline-flex items-center gap-1.5"><ArrowLeft size={14} /> Queue</Link>

  if (error && !s)
    return <>{back}{error instanceof ApiError && error.status === 404 ? <Empty title="No shipment with that AWB">It may not have been read from the TMS yet.</Empty> : <Failed error={error} retry={refetch} />}</>
  if (isPending) return <>{back}<Skeleton className="mb-5 h-14" /><div className="grid gap-5 xl:grid-cols-[18rem_1fr_21rem]"><Skeleton className="h-96" /><Skeleton className="h-96" /><Skeleton className="h-96" /></div></>

  return (
    <>
      {back}
      <div className="mb-5 flex flex-wrap items-center gap-x-4 gap-y-2">
        <h1 className="text-ink font-mono text-lg font-medium">{s.awb}</h1>
        <StateTag state={s.state} takeover={s.takeover} />
        <span>{REASON[s.reason] ?? s.reason}, failed {ago(s.attempted_at)} ago</span>
        <span className="ml-auto"><span className="text-muted">Next: </span><span className="text-ink font-medium">{s.next_action}</span></span>
      </div>
      {s.needs_human && (
        <div className="border-amber-mark/50 bg-amber-soft text-amber mb-5 flex items-center gap-2 rounded-lg border px-4 py-2.5 font-medium"><CircleAlert size={16} className="shrink-0" /> {s.needs_human.reason}. {s.needs_human.action}.</div>
      )}
      <div className="grid items-start gap-5 xl:grid-cols-[18rem_minmax(0,1fr)_21rem]">
        <div className="order-2 xl:order-1"><Facts s={s} run={run} busy={busy} /></div>
        <div className="order-1 min-w-0 xl:order-2"><Conversation s={s} run={run} busy={busy} /></div>
        <section aria-label="History" className="border-line bg-card order-3 rounded-lg border xl:h-[calc(100dvh-11.5rem)] xl:overflow-y-auto">
          <div className="border-line bg-card sticky top-0 z-20 border-b px-2 pt-1">
            <Tabs label="History" value={tab} onChange={setTab} items={[{ key: 'timeline', label: 'Timeline', count: s.timeline.filter((e) => e.type !== 'state').length }, { key: 'writes', label: 'TMS writes', count: s.actions.length }]} />
          </div>
          <div className="p-4">{tab === 'timeline' ? <Timeline events={[...s.timeline].reverse()} /> : <Writes s={s} />}</div>
        </section>
      </div>
    </>
  )
}
