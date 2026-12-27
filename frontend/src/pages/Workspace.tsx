import { useQuery } from '@tanstack/react-query'
import { ArrowRight, Bot, Check, ChevronRight, CircleAlert, CircleDashed, ExternalLink, Hand, Play, Send, ShieldCheck, Truck, User, UserRound } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { ApiError, api, useSession, useShipment, type Decision, type Message, type QueuePage, type Shipment, type Slot, type TimelineEvent } from '../api'
import { tmsStatus, useActions, useDraft, type Run } from '../actions'
import { Decisions, Receipts, extracted, intents, readBy } from '../insight'
import { ACTION, HTML_LANG, LANG, OUTCOME, REASON, SLOT, clock, dateTime, day, exact, inr, since, type Tone } from '../labels'
import { queuePlace } from '../nav'
import { DeskNote, StateOf, TakeOver, courierRun, hubText, slotText } from '../parts'
import { Why } from '../Peek'
import { VERDICT, type Dispute, type Evidence, type Verdict } from '../studio'
import { Said } from '../trace'
import { Button, Dialog, Empty, Failed, More, Segmented, Skeleton, Tabs, buttonClass, cx, toneText, useToast } from '../ui'

/** What the agent took from one customer message. */
function Reading({ e }: { e: TimelineEvent }) {
  const read = e.data as Decision['read']
  const parts = [...intents(read), ...extracted(read)]
  return <p className="text-info mt-1 max-w-[85%] text-xs">Read as {parts.length ? [...new Set(parts)].join(', ') : 'not understood'}</p>
}

/** The value a datetime field takes, in Indian time like every other time on the desk. */
const field = (t: number) => new Date(t + 330 * 60_000).toISOString().slice(0, 16)
const HOUR = 3_600_000
const label = 'text-ink mb-1 block font-medium'

/** Back to the desk with a note for the next person, what came of a call, and when to call again. */
function ToDesk({ note, setNote, busy, back, children }: { note: string; setNote: (t: string) => void; busy: boolean; back: (body: object, done: string) => void; children?: ReactNode }) {
  const [call, setCall] = useState<'none' | 'no_answer' | 'reached'>('none')
  const [at, setAt] = useState('')
  const [now] = useState(Date.now)
  const ten = Date.parse(`${field(now + 24 * HOUR).slice(0, 10)}T10:00:00+05:30`)
  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    const again = at ? new Date(`${at}:00+05:30`).toISOString() : undefined
    back({ desk: true, note: note.trim(), ...(call !== 'none' && { outcome: call }), ...(again && { call_again_at: again }) }, again ? `Back in the desk queue. Call again ${dateTime(again)}` : 'Back in the desk queue')
  }
  return (
    <form className="mt-4 space-y-4" onSubmit={submit}>
      <div><span className={label}>Did you call?</span><Segmented label="Did you call?" value={call} onChange={setCall} items={[{ key: 'none', label: 'No call' }, { key: 'no_answer', label: 'No answer' }, { key: 'reached', label: 'Reached' }]} /></div>
      <label className="block"><span className={label}>Note for the desk <span className="text-muted font-normal">optional</span></span><input className="field" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} placeholder="What the next person should know" /></label>
      <div>
        <label className="block"><span className={label}>Call again at <span className="text-muted font-normal">optional, India time, within 3 days</span></span><input type="datetime-local" className="field" min={field(now)} max={field(now + 72 * HOUR)} value={at} onChange={(e) => setAt(e.target.value)} /></label>
        <div className="mt-1.5 flex flex-wrap gap-1.5">{([['In 1 hour', now + HOUR], ['In 3 hours', now + 3 * HOUR], ['Tomorrow, 10 am', ten]] as const).map(([k, t]) => <Button key={k} small variant={at === field(t) ? 'primary' : undefined} aria-pressed={at === field(t)} onClick={() => setAt(at === field(t) ? '' : field(t))}>{k}</Button>)}</div>
        {at && <p className="text-muted mt-1.5 text-sm">Until then the case waits at the bottom of the desk queue.</p>}
      </div>
      <div className="space-y-2"><Button type="submit" variant="primary" busy={busy} className="w-full">Return to the desk queue</Button>{children}</div>
    </form>
  )
}

/** Nobody has to do anything more. When the hub moved a booked run, the new day is recorded here. */
function Handled({ s, note, setNote, busy, back, cancel }: { s: Shipment; note: string; setNote: (t: string) => void; busy: boolean; back: (body: object, done: string) => void; cancel: () => void }) {
  const wants = /hub/i.test(s.needs_human?.action ?? '')
  const [moved, setMoved] = useState<'' | 'no' | 'yes'>(!s.booking ? 'no' : s.needs_human ? (wants ? '' : 'no') : 'yes')
  const [days] = useState(() => Array.from({ length: 14 }, (_, i) => field(Date.now() + i * 24 * HOUR).slice(0, 10)))
  const run = courierRun(s)
  const submit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>
    const to = moved === 'yes' && { date: f.date, slot: f.slot as Slot }
    back({ handled: true, note: note.trim() || 'Moved with the courier hub', ...(to && { moved_to: to }) }, to ? `Courier run is now ${slotText(to)}` : 'Marked as handled')
  }
  return (
    <form className="mt-4 space-y-4" onSubmit={submit}>
      {run && (
        <fieldset><legend className={label}>Did the courier hub move the delivery?</legend>
          <p className="text-muted mb-1.5 text-sm">It is planned for {slotText(run)}.</p>
          <div className="flex flex-wrap gap-x-5 gap-y-1.5">{([['yes', 'Yes, to another time'], ['no', 'No, it stays']] as const).map(([k, l]) => <label key={k} className="flex cursor-pointer items-center gap-2"><input type="radio" name="moved" required className="accent-ink size-4" checked={moved === k} onChange={() => setMoved(k)} />{l}</label>)}</div>
        </fieldset>
      )}
      {moved === 'yes' && (
        <div>
          <div className="grid grid-cols-2 gap-3">
            <label className="block"><span className={label}>New day</span><select name="date" required className="field" defaultValue=""><option value="" disabled>Choose</option>{days.map((d) => <option key={d} value={d}>{day(d)}</option>)}</select></label>
            <label className="block"><span className={label}>Slot</span><select name="slot" required className="field" defaultValue=""><option value="" disabled>Choose</option>{Object.entries(SLOT).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
          </div>
          <p className="text-muted mt-1.5 text-sm">Only what the hub confirmed. {s.opted_out ? '' : 'The agent tells the customer the new time.'}</p>
        </div>
      )}
      <label className="block"><span className={label}>How was it handled?{moved === 'yes' && <span className="text-muted font-normal"> optional</span>}</span><input value={note} onChange={(e) => setNote(e.target.value)} autoFocus={!run} required={moved !== 'yes'} minLength={3} maxLength={300} className="field" placeholder={moved === 'yes' ? 'Who at the hub agreed' : 'Called, wants no change'} /></label>
      <div className="space-y-2"><Button type="submit" variant="primary" busy={busy} className="w-full">Mark as handled</Button><Button variant="ghost" className="w-full" onClick={cancel}>Back</Button></div>
    </form>
  )
}

/** Ends an operator's turn. A request that nobody answered goes back to the desk, unless a note says how it was handled. */
function ResumeDialog({ s, run, busy, onClose, onDone }: { s: Shipment; run: Run; busy: boolean; onClose: () => void; onDone: (what: string) => void }) {
  const [step, setStep] = useState<'choose' | 'desk' | 'handled'>('choose')
  const [note, setNote] = useState('')
  const name = s.name_masked.split(' ')[0]
  const back = (body: object, done: string) => void run('release', body).then(() => onDone(done), () => {})
  if (step === 'handled') return <Dialog title="Mark as handled" onClose={onClose}><p>The case leaves the desk queue.</p><Handled s={s} note={note} setNote={setNote} busy={busy} back={back} cancel={() => setStep('choose')} /></Dialog>
  if (s.needs_human || step === 'desk')
    return (
      <Dialog title={s.needs_human ? 'Hand back' : 'Return to the desk queue'} onClose={onClose}>
        {s.needs_human && <p className="text-ink font-medium">{s.needs_human.reason}. {s.needs_human.silent ? `You have not written to ${name}.` : 'This stays open until someone marks it as handled.'}</p>}
        <p className="mt-1">In the queue a colleague can take it. The agent keeps everything agreed so far.</p>
        <ToDesk note={note} setNote={setNote} busy={busy} back={back}>{s.needs_human ? <Button className="w-full" onClick={() => setStep('handled')}>Mark as handled</Button> : <Button variant="ghost" className="w-full" onClick={() => setStep('choose')}>Back</Button>}</ToDesk>
      </Dialog>
    )
  const missed = s.unread > 0
  const ask = !s.booking && !s.outcomes.includes('RTO_CONFIRMED')
  const queue = (primary?: boolean) => <Button variant={primary ? 'primary' : undefined} busy={busy} className="w-full" onClick={() => setStep('desk')}>Return to the desk queue</Button>
  return (
    <Dialog title="Hand back to the agent" onClose={onClose}>
      {missed && <p className="text-ink mb-2 font-medium">{name} wrote {since(s.last_customer_at)} and nobody has answered that message.</p>}
      <p>The agent keeps everything agreed so far. It asks for a new yes before any change.</p>
      <div className="mt-4 space-y-2">
        {missed && queue(true)}
        {ask && <Button variant={missed ? undefined : 'primary'} busy={busy} className="w-full" onClick={() => back({ ask: true }, 'The agent asked the customer again')}>Ask the open question now</Button>}
        {(!missed || s.takeover?.acted) && <Button busy={busy} className="w-full" onClick={() => back({}, 'The agent will answer the next message')}>Wait for the customer to write</Button>}
        {s.booking && <Button busy={busy} className="w-full" onClick={() => setStep('handled')}>The hub moved the delivery</Button>}
        {!missed && queue()}
      </div>
    </Dialog>
  )
}

/** One case is finished: the next one is a click away, without a trip back to the queue. */
function NextCase({ awb, what }: { awb: string; what: string }) {
  const { data, error } = useQuery({ queryKey: ['queue', 'next', awb], queryFn: () => api<QueuePage>('/ops/shipments?view=desk&owner=@none&per_page=20'), refetchInterval: 10_000 })
  const next = data?.rows.find((r) => r.awb !== awb && !(r.call_again_at && Date.parse(r.call_again_at) > Date.now()))
  const go = useRef<HTMLAnchorElement>(null)
  useEffect(() => go.current?.focus(), [!next])
  return (
    <div role="status" className="bg-ok-soft flex flex-wrap items-center justify-between gap-x-6 gap-y-2 px-4 py-2.5 sm:px-6">
      <p className="text-ink flex min-w-0 items-start gap-2"><Check size={16} className="text-ok mt-0.5 shrink-0" aria-hidden="true" /><span><span className="font-semibold">{what}.</span> {next ? `Next: ${next.name_masked.replace(/\.$/, '')}. ${next.needs_human?.reason ?? next.next_action}.` : data ? 'No more cases at the desk.' : error ? 'The next case could not be loaded.' : ''}</span></p>
      {next ? <Link ref={go} to={`/shipments/${next.awb}`} className={buttonClass('primary')}>Next case <ArrowRight size={15} /></Link> : (data || error) && <Link to={queuePlace.get()} className={buttonClass()}>Back to the queue</Link>}
    </div>
  )
}

/** Who answers the customer now, in one line under the chat. */
function answering(s: Shipment): string {
  if (s.takeover) return `${s.takeover.by} has this conversation. The agent is paused.`
  if (s.mode === 'paused') return 'The agent is stopped. Take over to reply.'
  if (s.needs_human) return 'Waiting for the desk. Take over to reply. Until then the agent still answers simple questions.'
  if (s.status === 'returned') return 'Return confirmed. Nothing left to send.'
  if (s.status === 'delivered') return 'Delivered, as reported by the TMS.'
  if (s.status === 'booked') return 'Booked. The agent answers if the customer writes again.'
  if (s.status === 'closed') return 'Closed. The agent answers if the customer writes again.'
  if (s.status === 'unconfirmed') return 'Waiting for the TMS. The agent tells the customer once it is confirmed.'
  if (s.status === 'new') return 'The agent will write first.'
  return 'The agent answers this customer. Take over to write yourself.'
}

function Conversation({ s, run, busy, handBack }: { s: Shipment; run: Run; busy: boolean; handBack: () => void }) {
  const [text, setText] = useDraft(s.awb)
  const [failed, setFailed] = useState('')
  const box = useRef<HTMLDivElement>(null)
  const mine = s.takeover?.by === useSession().data?.name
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
    setFailed('')
    await run('messages', { text: text.trim() }, undefined, true).then(() => setText(''), (e: Error) => setFailed(e.message))
  }

  return (
    <section aria-label="Conversation" className="bg-card flex h-full min-h-[30rem] min-w-0 flex-col">
      <header className="border-line flex min-h-12 flex-wrap items-center justify-between gap-2 border-b px-4 py-1.5 sm:px-6">
        <h2 className="sign text-lg">Conversation <span className="text-muted ml-1 font-sans text-sm font-normal">{LANG[s.language]}{!s.last_customer_at && ' (assumed)'}</span></h2>
        <div className="flex gap-2">
          <a href={`/chat/${s.conversation_id}`} target="_blank" rel="noreferrer" className="text-muted hover:text-ink inline-flex h-8 items-center gap-1.5 px-1 text-sm">Customer view <ExternalLink size={13} /></a>
          {mine ? <Button small busy={busy} onClick={handBack}><Play size={14} /> Hand back</Button>
            : !s.opted_out && <TakeOver small s={s} run={run} busy={busy} variant={s.needs_human && !s.takeover ? 'primary' : undefined}>{s.done ? 'Reopen conversation' : 'Take over'}</TakeOver>}
        </div>
      </header>

      <div ref={box} className="bg-canvas/60 relative flex-1 space-y-3 overflow-y-auto px-4 py-4 sm:px-6" tabIndex={0} role="log" aria-label="Messages">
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
              <Said who={m.sender} lang={HTML_LANG[s.language]}>{m.text}</Said>
              {read && <Reading e={read} />}
              <p className="text-muted mt-0.5 text-xs">{inbound ? 'Customer' : m.sender === 'human' ? m.by : 'Agent'} · {clock(m.at)}</p>
            </div>
          )
        })}
      </div>

      <footer className="border-line border-t px-4 py-3 sm:px-6">
        {failed && <p role="alert" className="bg-bad-soft text-bad mb-2.5 flex items-start gap-2 rounded-md px-3 py-2"><CircleAlert size={16} className="mt-0.5 shrink-0" aria-hidden="true" /><span>{failed}</span></p>}
        {s.opted_out ? (
          <p className="text-muted px-1 py-1.5">This customer said STOP. No one can message them again.</p>
        ) : mine ? (
          <>
          {!s.outcomes.includes('RTO_CONFIRMED') && <Tools s={s} run={run} busy={busy} />}
          <form onSubmit={send} className="flex items-end gap-2">
            <textarea
              id="reply" aria-label="Message to the customer" rows={2} maxLength={1000} value={text}
              onChange={(e) => { setText(e.target.value); setFailed('') }}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form?.requestSubmit() } }}
              placeholder={`Reply in ${LANG[s.language]}. No discounts or refunds.`} className="field h-auto resize-none py-2"
            />
            <Button type="submit" variant="primary" busy={busy} disabled={!text.trim()}><Send size={14} /> Send</Button>
          </form>
          </>
        ) : (
          <p className="text-muted flex items-center gap-2 px-1 py-1.5">
            {s.takeover || s.needs_human ? <User size={15} className="shrink-0" aria-hidden="true" /> : <Bot size={15} className="shrink-0" aria-hidden="true" />} {answering(s)}
          </p>
        )}
        {!mine && text && <p className="text-muted flex items-start gap-3 px-1 pb-1 text-sm"><span className="min-w-0 flex-1 break-words">Your reply was not sent: “{text}”</span><button type="button" className="text-ink font-medium underline" onClick={() => setText('')}>Discard</button></p>}
      </footer>
    </section>
  )
}

const ACTOR = {
  customer: { icon: UserRound, label: 'Customer', color: 'text-info bg-info-soft' },
  agent: { icon: Bot, label: 'Agent', color: 'text-ink bg-canvas-2' },
  human: { icon: Hand, label: 'Desk', color: 'text-warn bg-warn-soft' },
  tms: { icon: Truck, label: 'TMS', color: 'text-ok bg-ok-soft' },
  system: { icon: ShieldCheck, label: 'System', color: 'text-muted bg-canvas-2' },
}

/** Old and new entries in one spelling, dates as people say them. */
const words = (text: string) => text.replace(/\b\d{4}-\d{2}-\d{2}\b/g, (d) => day(d)).replace(/\bReattempt\b/g, 'Re-attempt').replace(/\breattempt\b/g, 're-attempt')

const BAD = ['tms_rejected', 'tms_no_answer', 'action_conflict', 'action_rejected']
/** These stand on their own. Everything else the agent and the TMS did belongs to the customer message before it. */
const ALONE = ['ndr_received', 'contacted', 'reminder', 'tms_closed', 'opted_out']

function Entry({ e, line }: { e: TimelineEvent; line: boolean }) {
  const a = ACTOR[e.actor]
  const d = e.data as { detail?: string; attempts?: number }
  const found = e.type === 'understood' ? extracted(e.data as Decision['read']) : []
  return (
    <li className="relative flex gap-3 pb-3.5 last:pb-0">
      {line && <span aria-hidden="true" className="bg-line absolute top-6 bottom-0 left-[0.6875rem] w-px" />}
      <span className={cx('z-10 grid size-6 shrink-0 place-items-center rounded-full', BAD.includes(e.type) ? 'bg-bad-soft text-bad' : a.color)}><a.icon size={13} aria-hidden="true" /></span>
      <div className="min-w-0 flex-1">
        <p className="text-ink leading-6"><span className="sr-only">{a.label}: </span>{words(e.title)}</p>
        {!!found.length && <p className="text-muted text-sm">Found: {found.join(', ')}</p>}
        {d.detail && <p className="text-muted text-sm break-words">{words(d.detail)}</p>}
        <p className="text-faint text-xs">{a.label} · <time title={exact(e.at)}>{dateTime(e.at)}</time>{(d.attempts ?? 1) > 1 && ` · ${d.attempts} tries`}</p>
      </div>
    </li>
  )
}

/** Newest first. One customer message is one entry: the quote, what came of it, and the steps on request. */
function Timeline({ s }: { s: Shipment }) {
  const [who, setWho] = useState<'all' | keyof typeof ACTOR>('all')
  const groups: { e: TimelineEvent; steps: TimelineEvent[] }[] = []
  let turn: { e: TimelineEvent; steps: TimelineEvent[] } | null = null
  for (const e of s.timeline) {
    if (e.type === 'state') continue  // bookkeeping: shown under Agent, left out of the overall story
    if (e.type === 'customer_replied') groups.push((turn = { e, steps: [] }))
    else if (turn && e.actor !== 'human' && !ALONE.includes(e.type)) turn.steps.push(e)
    else { groups.push({ e, steps: [] }); if (e.actor === 'human' || e.type === 'ndr_received') turn = null }
  }
  const flat = s.timeline.filter((e) => e.actor === who).reverse()
  const quote = (e: TimelineEvent) => s.messages.filter((m) => m.sender === 'customer' && m.id < e.id).at(-1)?.text
  const result = (e: TimelineEvent) => s.decisions.find((d) => d.at === e.at)?.decided
  return (
    <>
      <div className="mb-3 flex flex-wrap gap-1.5" role="group" aria-label="Filter timeline">
        {(['all', 'customer', 'agent', 'human', 'tms'] as const).map((k) => (
          <button key={k} type="button" aria-pressed={who === k} onClick={() => setWho(k)} className={cx('rounded-full border px-2.5 py-0.5 text-sm', who === k ? 'border-ink bg-ink text-white' : 'border-line-2 text-muted hover:text-ink')}>
            {k === 'all' ? 'Everything' : ACTOR[k].label}
          </button>
        ))}
      </div>
      {!(who === 'all' ? groups : flat).length && <p className="text-muted py-6 text-center">Nothing recorded yet.</p>}
      {who !== 'all' ? <ol>{flat.map((e, i) => <Entry key={e.id} e={e} line={i < flat.length - 1} />)}</ol> : (
        <ol>
          {[...groups].reverse().map((g, i) => {
            const line = i < groups.length - 1
            const text = g.e.type === 'customer_replied' ? quote(g.e) : undefined
            if (!text) return <Entry key={g.e.id} e={g.e} line={line} />
            const bad = g.steps.some((x) => BAD.includes(x.type))
            return (
              <li key={g.e.id} className="relative flex gap-3 pb-3.5 last:pb-0">
                {line && <span aria-hidden="true" className="bg-line absolute top-6 bottom-0 left-[0.6875rem] w-px" />}
                <span className={cx('z-10 grid size-6 shrink-0 place-items-center rounded-full', ACTOR.customer.color)}><UserRound size={13} aria-hidden="true" /></span>
                <div className="min-w-0 flex-1">
                  <p className="text-ink line-clamp-3 leading-6 break-words" lang={HTML_LANG[s.language]}><span className="sr-only">Customer: </span>“{text}”</p>
                  <p className="text-body text-sm">{result(g.e) ?? 'Kept for the person who has the conversation'}</p>
                  <p className="text-faint text-xs">Customer · <time title={exact(g.e.at)}>{dateTime(g.e.at)}</time></p>
                  {g.steps.length > 0 && <More className="mt-1" label={<>{g.steps.length} {g.steps.length === 1 ? 'step' : 'steps'}{bad && <span className="text-bad font-normal">, one did not go through</span>}</>}><ol>{g.steps.map((x, j) => <Entry key={x.id} e={x} line={j < g.steps.length - 1} />)}</ol></More>}
                </div>
              </li>
            )
          })}
        </ol>
      )}
    </>
  )
}

/** The full number, only for the person who has the conversation, and only until they leave the page. */
function Phone({ s }: { s: Shipment }) {
  const mine = s.takeover?.by === useSession().data?.name
  const toast = useToast()
  const [phone, setPhone] = useState('')
  const [busy, setBusy] = useState(false)
  if (!mine) return <span className="text-muted">{s.phone_masked}</span>
  if (phone) return <a href={`tel:${phone.replace(/[^+\d]/g, '')}`} className="font-medium underline">{phone}</a>
  const show = () => { setBusy(true); api<{ phone: string }>(`/ops/shipments/${s.awb}/phone`, { method: 'POST', body: {} }).then((r) => setPhone(r.phone), (e: Error) => toast(e.message, 'error')).finally(() => setBusy(false)) }
  return <span className="text-muted">{s.phone_masked} <Button small busy={busy} className="ml-1.5" onClick={show}>Show number</Button></span>
}

/** Only what the TMS answered, with the time it answered. */
function Pincode({ s }: { s: Shipment }) {
  const p = s.pincode_check
  if (!p) return <span className="text-muted">Not checked with the TMS yet</span>
  return <><span className={cx('font-medium', toneText(p.serviceable ? 'ok' : 'bad'))}>Pincode {p.pincode}: TMS says {p.serviceable ? 'serviceable' : 'not serviceable'}</span><span className="text-muted block text-sm">Checked {dateTime(p.at)}</span></>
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
            <p className="text-muted text-sm">The pincode is checked with the TMS before anything is saved.</p>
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

/** Changes an operator can make, next to the message box, once they hold the conversation. */
function Tools({ s, run, busy }: { s: Shipment; run: Run; busy: boolean }) {
  const [dialog, setDialog] = useState<'reattempt' | 'address' | 'prepaid' | 'rto' | null>(null)
  return (
    <div className="mb-2.5 flex flex-wrap items-center gap-2">
      <span className="text-muted mr-1 text-sm">Change in the TMS</span>
      <Button small onClick={() => setDialog('reattempt')} disabled={!!s.booking}>Book slot</Button>
      <Button small onClick={() => setDialog('address')}>Fix address</Button>
      <Button small onClick={() => setDialog('prepaid')} disabled={s.payment_mode !== 'COD'}>Go prepaid</Button>
      <Button small variant="danger" onClick={() => setDialog('rto')} disabled={!!s.booking}>Return</Button>
      {s.booking && <p className="text-muted w-full text-sm">Already booked. Ask the courier hub to move it, then hand back and record the new day.</p>}
      {dialog && <ActionDialog kind={dialog} s={s} run={run} busy={busy} onClose={() => setDialog(null)} />}
    </div>
  )
}

/** Agreed or half-agreed details, in words. */
function pendingText(p: NonNullable<Shipment['pending']>) {
  return [
    p.address && [p.address.line1, p.address.landmark && `near ${p.address.landmark}`, p.address.city, p.address.pincode].filter(Boolean).join(', '),
    p.reattempt && slotText(p.reattempt),
    p.prepaid && 'Pay online instead of cash',
    p.rto && 'Return to seller',
  ].filter(Boolean) as string[]
}

/** The facts, with the outcome first. */
function Summary({ s }: { s: Shipment }) {
  const facts: [string, ReactNode][] = [
    ['Customer', <>{s.name_masked} · <Phone key={s.awb} s={s} /></>],
    ['Address', [s.address?.line1, s.address?.landmark && `near ${s.address.landmark}`, s.address?.city, s.address?.pincode].filter(Boolean).join(', ')],
    ['Pincode', <Pincode key="pin" s={s} />],
    ['Order', <>{s.item}<span className="text-muted"> · {s.brand}</span></>],
    ['Payment', <>{inr(s.amount)}, {s.payment_mode === 'COD' ? 'cash on delivery' : s.outcomes.includes('PREPAID_REQUESTED') ? 'online. Link sent by the TMS, payment not confirmed' : 'prepaid order'}</>],
    ['Courier said', s.remark || 'Nothing recorded'],
    ['Attempt', <>Number {s.attempt_no}{s.attempted_at && `, ${dateTime(s.attempted_at)}`}</>],
    ['TMS status', tmsStatus(s)],
    ...(s.desk_note || s.call_again_at ? [['Desk note', <DeskNote key="note" r={s} />] as [string, ReactNode]] : []),
    ...(s.next_reminder_at ? [['Reminder due', dateTime(s.next_reminder_at)] as [string, ReactNode]] : []),
    ...(s.reminder_sent_at ? [['Reminder sent', dateTime(s.reminder_sent_at)] as [string, ReactNode]] : []),
    ...(s.llm.calls ? [['Model cost', `${inr(s.llm.cost_inr)}, ${s.llm.calls} ${s.llm.calls === 1 ? 'call' : 'calls'}`] as [string, ReactNode]] : []),
  ]
  return (
    <>
      {s.hub_booking && <p className="bg-info-soft text-info mb-3 flex items-start gap-2 rounded-md px-3 py-2.5 font-medium"><Truck size={16} className="mt-0.5 shrink-0" aria-hidden="true" /><span>Courier run: {slotText(s.hub_booking)}<span className="block text-sm font-normal">Moved with the hub, noted by {s.hub_booking.by}, {dateTime(s.hub_booking.at)}. Delivery not reported yet</span></span></p>}
      {s.outcomes.map((o) => (
        <p key={o} className={cx('mb-3 flex items-start gap-2 rounded-md px-3 py-2.5 font-medium', o === 'RTO_CONFIRMED' ? 'bg-bad-soft text-bad' : 'bg-ok-soft text-ok')}><Check size={16} className="mt-0.5 shrink-0" aria-hidden="true" /><span>{OUTCOME[o].label}{o === 'REATTEMPT_SCHEDULED' && s.hub_booking ? <span className="block text-sm font-normal">The TMS shows {s.booking ? slotText(s.booking) : 'no day'}</span> : o === 'REATTEMPT_SCHEDULED' && s.booking && <>: {slotText(s.booking)}<span className="block text-sm font-normal">Delivery not reported yet</span></>}</span></p>
      ))}
      {s.pending && <div className="bg-warn-soft mb-3 rounded-md px-3 py-2.5"><p className="text-warn text-xs font-medium">{s.state === 'ACTION_PENDING' ? 'Agreed, waiting for the TMS' : s.proposal?.status === 'open' ? 'Waiting for a person to decide' : s.state === 'CONFIRMING_ACTION' ? 'Waiting for the customer to say yes' : 'Collected so far'}</p>{pendingText(s.pending).map((t) => <p key={t} className="text-ink mt-0.5 font-medium">{t}</p>)}</div>}
      <dl className="divide-line divide-y">{facts.map(([k, v]) => <div key={k} className="grid grid-cols-[6.5rem_minmax(0,1fr)] gap-3 py-2 first:pt-0"><dt className="text-muted">{k}</dt><dd className="text-ink break-words">{v}</dd></div>)}</dl>
      {s.priority.level !== 'none' && <More className="border-line mt-1 border-t pt-3" label={`Priority ${s.priority.score}, ${s.priority.level}`}><Why p={s.priority} /></More>}
    </>
  )
}

const TABS = ['overview', 'decisions', 'receipts', 'timeline', 'dispute'] as const
type Tab = (typeof TABS)[number]

const said = (d: Dispute) => d.claims.map((c) => c.text).join('. ')

/** Both versions, what the TMS can prove, what is missing, and a person's decision. */
function DisputePanel({ s, run, busy }: { s: Shipment; run: Run; busy: boolean }) {
  const toast = useToast()
  const { data, error, isPending, refetch } = useQuery({ queryKey: ['evidence', s.awb], queryFn: () => api<{ evidence: Evidence[] }>(`/ops/shipments/${s.awb}/evidence`), staleTime: 60_000 })
  const d = s.dispute!
  const [again, setAgain] = useState(false)
  const [note, setNote] = useDraft(`${s.awb}:dispute`)
  const missing = data?.evidence.filter((e) => !e.have).map((e) => e.item.toLowerCase()) ?? []
  const request = () => [`AWB ${s.awb}, attempt ${d.carrier.attempt_no}${d.carrier.attempted_at ? `, recorded ${dateTime(d.carrier.attempted_at)}` : ''}.`, `Recorded reason: ${d.carrier.remark || REASON[d.carrier.reason]}.`, `The customer says: ${said(d).toLowerCase()}.`, `Please send what you have of: ${missing.join(', ')}.`, 'We have not decided who is right.'].join('\n')
  return (
    <div className="space-y-6">
      <dl className="divide-line border-line grid grid-cols-2 divide-x border-b pb-4">
        <div className="pr-4"><dt className="text-muted text-xs">Customer says</dt><dd className="text-ink mt-0.5 font-medium">{said(d)}</dd><dd className="text-muted text-xs">{dateTime(d.at)}</dd></div>
        <div className="pl-4"><dt className="text-muted text-xs">Courier recorded</dt><dd className="text-ink mt-0.5 font-medium">{d.carrier.remark || REASON[d.carrier.reason]}</dd><dd className="text-muted text-xs">Attempt {d.carrier.attempt_no}{d.carrier.attempted_at && `, ${dateTime(d.carrier.attempted_at)}`}</dd></div>
      </dl>
      <div>
        <div className="mb-2 flex items-center justify-between gap-3"><h3 className="sign text-lg">Evidence</h3>{missing.length > 0 && <Button small onClick={() => navigator.clipboard.writeText(request()).then(() => toast('Request copied. Send it to the courier hub.'), () => toast('The browser did not allow copying', 'error'))}>Copy request to the hub</Button>}</div>
        {error ? <Failed error={error} retry={refetch} /> : isPending ? <Skeleton className="h-40" /> : (
          <ul className="divide-line divide-y">{data.evidence.map((e) => (
            <li key={e.item} className="flex gap-2 py-2">{e.have ? <Check size={15} className="text-ok mt-0.5 shrink-0" aria-label="On record" /> : <CircleDashed size={15} className="text-muted mt-0.5 shrink-0" aria-label="Missing" />}<div className="min-w-0"><p className={e.have ? 'text-ink' : 'text-muted'}><span className="font-medium">{e.item}.</span> {e.shows}.</p><p className="text-muted text-sm">{e.limit}</p></div></li>
          ))}</ul>
        )}
      </div>
      {d.decision && !again ? (
        <div className="border-line border-t pt-4"><h3 className="text-ink font-semibold">{VERDICT[d.decision.verdict]}</h3><p>{d.decision.note}</p><p className="text-muted text-xs">Decided by {d.decision.by}, {dateTime(d.decision.at)}</p><Button small className="mt-3" onClick={() => { setNote(d.decision!.note); setAgain(true) }}>Change decision</Button></div>
      ) : (
        <form className="border-line space-y-3 border-t pt-4" onSubmit={(e) => { e.preventDefault(); run('dispute', Object.fromEntries(new FormData(e.currentTarget)), d.decision ? 'Decision changed' : 'Decision recorded').then(() => { setNote(''); setAgain(false) }, () => {}) }}>
          <h3 className="sign text-lg">{d.decision ? 'Change the decision' : 'Decide'}</h3>
          <div className="space-y-1.5">{(Object.keys(VERDICT) as Verdict[]).map((v) => <label key={v} className="flex cursor-pointer items-center gap-2"><input type="radio" name="verdict" value={v} required defaultChecked={d.decision?.verdict === v} className="accent-ink size-4" />{VERDICT[v]}</label>)}</div>
          <label className="block"><span className="text-ink mb-1 block font-medium">What it rests on</span><input name="note" className="field" required minLength={3} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} /></label>
          <div className="flex gap-2"><Button type="submit" variant="primary" busy={busy}>{d.decision ? 'Record new decision' : 'Record decision'}</Button>{d.decision && <Button variant="ghost" onClick={() => { setNote(''); setAgain(false) }}>Cancel</Button>}</div>
          <p className="text-muted text-sm">{d.decision && 'The timeline keeps the first decision too. '}For the courier review only. Nothing is sent to the TMS or the customer.</p>
        </form>
      )}
    </div>
  )
}

/** What the agent would do, waiting for a person. */
function ProposalBar({ s, run, busy }: { s: Shipment; run: Run; busy: boolean }) {
  const p = s.proposal!
  const act = (verdict: string, done: string) => run('proposal', { id: p.id, verdict }, done).catch(() => {})
  const shadow = p.mode !== 'assisted'
  return (
    <div role="status" className="bg-warn-soft flex flex-wrap items-center justify-between gap-x-6 gap-y-2 px-4 py-2.5 sm:px-6">
      <p className="text-ink min-w-0"><span className="font-semibold">{shadow ? 'Shadow recommendation' : 'Needs your approval'}: {p.change}.</span> Agreed {since(p.at)}. Not sent to the TMS.</p>
      <div className="flex gap-2">
        {shadow ? <><Button busy={busy} onClick={() => act('agree', 'Recorded. Take over to make the change yourself.')}>It is right</Button><Button busy={busy} onClick={() => act('disagree', 'Recorded as wrong')}>It is wrong</Button></>
          : <><Button variant="primary" busy={busy} onClick={() => act('approve', 'Approved')}>Approve and send</Button><Button variant="danger" busy={busy} onClick={() => act('reject', 'Rejected. Take over to tell the customer.')}>Reject</Button></>}
      </div>
    </div>
  )
}

/** The rescue in five stops: what happened, what they want, what we understood, what the TMS did, what comes next. */
function Journey({ s, open, finish }: { s: Shipment; open: (t: Tab) => void; finish: () => void }) {
  const last = [...s.messages].reverse().find((m) => m.sender === 'customer')
  const me = useSession().data?.name
  const other = s.takeover && s.takeover.by !== me ? s.takeover.by : null
  const says = (d: Decision) => [...new Set([...intents(d.read), ...extracted(d.read)])]
  // The reading must belong to the quoted message. The agent reads nothing while a person has the chat.
  const own = last && s.decisions.find((d) => d.at >= last.at)
  const bareYes = !!own && says(own).length === 1 && says(own)[0] === 'yes'
  const wish = bareYes ? s.decisions.find((d) => d.at < own.at && says(d).some((i) => i !== 'yes')) : undefined
  const read = wish ?? own
  const parts = read ? says(read) : []
  const heard = wish ? (s.messages.filter((m) => m.sender === 'customer' && m.at <= wish.at).at(-1) ?? last) : last
  // An open complaint stays in front until someone decides it, even when a slot is booked.
  const complaint = s.dispute?.status === 'open' ? s.dispute : null
  const quote = (complaint && s.messages.find((m) => m.id === complaint.message_id)) || heard
  const complained = !!complaint && quote?.id === complaint.message_id
  const r = s.receipts[0]
  const tms: [string, string, Tone | null] = !r
    ? ['Nothing sent yet', s.proposal?.status === 'open' ? 'Waiting for a person to decide' : s.state === 'CONFIRMING_ACTION' ? 'Waiting for a yes' : 'No change without a clear yes', null]
    : r.status === 'accepted'
      ? [`${ACTION[r.kind]} accepted`, r.resolved_at ? since(r.resolved_at) : 'Confirmed by the TMS', r.kind === 'rto' ? 'bad' : 'ok']
      : r.status === 'pending' ? [`${ACTION[r.kind]} not confirmed`, 'Retrying with the same key', 'warn']
        : r.status === 'rejected' ? [`${ACTION[r.kind]} refused`, r.error ?? 'The TMS said no', 'bad']
          : [`${ACTION[r.kind]} dropped`, 'A newer failed attempt replaced it', null]
  const agreed = s.hub_booking ? hubText(s.hub_booking) : s.booking ? slotText(s.booking) : s.pending ? pendingText(s.pending).join('; ') : ''
  const stops: { q: string; a: ReactNode; note: ReactNode; tone: Tone | null; soft?: boolean; act?: () => void }[] = [
    { q: 'Failed', a: REASON[s.reason] ?? s.reason, note: `Attempt ${s.attempt_no}, ${since(s.attempted_at)}`, tone: 'neutral' },
    { q: 'Customer', a: last ? <span lang={HTML_LANG[s.language]}>“{quote!.text}”</span> : 'No reply yet', note: complained ? (s.booking ? `Then agreed ${slotText(s.booking)}` : `Disputes the courier, ${since(quote!.at)}`) : last ? `${LANG[s.language]}, ${since(quote!.at)}${wish ? ', then yes' : ''}` : s.contacted_at ? `First message ${since(s.contacted_at)}` : 'Not contacted yet', tone: complained ? 'warn' : last ? 'info' : null, soft: !last, act: () => open(complained ? 'dispute' : 'timeline') },
    { q: 'Understood', a: parts.length ? parts[0][0].toUpperCase() + parts.join(', ').slice(1) : read ? 'Not understood' : s.opted_out ? 'Stop all messages' : last ? 'Not read by the agent' : 'Nothing to read yet', note: read ? readBy(read.read) : s.opted_out ? 'Final. No one can message again' : last && s.takeover ? `${other ?? 'You'} ${other ? 'has' : 'have'} this conversation` : 'Read when the customer writes', tone: read ? 'info' : null, soft: !read, act: () => open('decisions') },
    { q: 'TMS', a: tms[0], note: tms[1], tone: tms[2], soft: !r, act: () => open('receipts') },
    { q: 'Next', a: s.next_action, note: other ? `With ${other}` : (s.needs_human?.reason ?? (agreed || (s.takeover ? 'You have this conversation' : 'Nothing for the desk'))), tone: s.needs_human || (s.done && complaint) ? 'warn' : null, act: s.takeover?.by === me ? (s.unread ? () => document.getElementById('reply')?.focus() : finish) : s.done && complaint ? () => open('dispute') : undefined },
  ]
  const fill: Record<Tone, string> = { neutral: 'border-ink-3 bg-ink-3', info: 'border-info-mark bg-info-mark', ok: 'border-ok-mark bg-ok-mark', warn: 'border-warn-mark bg-warn-mark', bad: 'border-bad-mark bg-bad-mark' }
  return (
    <ol aria-label="Progress" className="bg-card border-line grid border-b px-1 py-1 sm:px-3 lg:grid-cols-5">
      {stops.map((c, i) => (
        <li key={c.q} className="relative min-w-0">
          {i < stops.length - 1 && <span aria-hidden="true" className={cx('absolute lg:top-[1.0625rem] lg:right-[-0.75rem] lg:left-[1.9rem] lg:h-0.5 max-lg:top-7 max-lg:bottom-[-0.75rem] max-lg:left-[1.0625rem] max-lg:w-0.5', stops[i + 1].tone ? 'bg-ink-3' : 'bg-line')} />}
          <Stop act={c.act} className="grid h-full w-full grid-cols-[0.875rem_minmax(0,1fr)] content-start gap-x-3 gap-y-0.5 rounded-md px-3 py-2.5 text-left transition-colors lg:flex lg:flex-col lg:items-start lg:justify-start">
            <span aria-hidden="true" className={cx('relative z-10 mt-0.5 block size-3.5 rounded-full border-[3px] lg:mb-2', c.tone ? fill[c.tone] : 'border-line-2 bg-card')} />
            <span className="block min-w-0">
              <span className="text-muted block text-xs">{c.q}</span>
              <span className={cx('line-clamp-2 font-medium', c.soft ? 'text-muted' : c.tone && c.tone !== 'neutral' && c.tone !== 'info' ? toneText(c.tone) : 'text-ink')}>{c.a}</span>
              <span className={cx('text-muted text-xs', c.q === 'Next' && s.hub_booking ? 'line-clamp-2' : 'line-clamp-1')}>{c.note}</span>
            </span>
          </Stop>
        </li>
      ))}
    </ol>
  )
}
/** A stop is a button only when it leads somewhere. */
const Stop = ({ act, className, children }: { act?: () => void; className: string; children: ReactNode }) =>
  act ? <button type="button" onClick={act} className={cx(className, 'hover:bg-canvas')}>{children}</button> : <div className={className}>{children}</div>

export function Workspace() {
  const { awb = '' } = useParams()
  const { data: s, error, isPending, refetch } = useShipment(awb)
  const { run, busy } = useActions(awb)
  const me = useSession().data?.name
  const other = s?.takeover && s.takeover.by !== me ? s.takeover.by : null
  const [params, setParams] = useSearchParams()
  const tab = TABS.find((t) => t === params.get('tab')) ?? 'overview'
  const setTab = (t: Tab) => setParams((now) => { if (t === 'overview') now.delete('tab'); else now.set('tab', t); return now }, { replace: true })
  const [resuming, setResuming] = useState(false)
  const [finished, setFinished] = useState('')
  const panel = useRef<HTMLElement>(null)
  const bar = (children?: ReactNode) => (
    <header className="bg-card border-line flex min-h-14 flex-wrap items-center gap-x-3 gap-y-1 border-b px-4 py-2 sm:px-6">
      <Link to={queuePlace.get()} className="text-muted hover:text-ink text-sm hover:underline">Queue</Link><ChevronRight size={13} className="text-faint" aria-hidden="true" />
      {children}
    </header>
  )

  if (error && !s)
    return <>{bar()}{error instanceof ApiError && error.status === 404 ? <Empty title="No shipment with that AWB">It may not have been read from the TMS yet.</Empty> : <div className="p-6"><Failed error={error} retry={refetch} /></div>}</>
  if (isPending) return <>{bar()}<div className="space-y-5 p-6"><Skeleton className="h-16" /><div className="grid gap-5 xl:grid-cols-[1fr_26rem]"><Skeleton className="h-96" /><Skeleton className="h-96" /></div></div></>

  const open = (t: Tab) => {
    setTab(t)
    if (panel.current && panel.current.getBoundingClientRect().top > innerHeight * 0.7) panel.current.scrollIntoView({ behavior: 'smooth' })
  }
  return (
    <div className="flex flex-col xl:h-[calc(100dvh-var(--bar,0px))]">
      {bar(
        <>
          <h1 className="text-ink font-mono text-lg font-medium">{s.awb}</h1>
          <StateOf r={s} loud />
          <span className="text-muted text-sm sm:ml-auto">{s.name_masked}, {s.city} · {s.brand} · {inr(s.amount)} {s.payment_mode === 'COD' ? 'COD' : s.outcomes.includes('PREPAID_REQUESTED') ? 'online' : 'prepaid'}</span>
        </>,
      )}
      {finished && s.takeover?.by !== me && <NextCase awb={s.awb} what={finished} />}
      {s.proposal?.status === 'open' && !(s.takeover && s.takeover.by !== me) ? <ProposalBar s={s} run={run} busy={busy} /> : s.needs_human && (
        <p role="status" className="bg-warn-soft text-ink flex items-start gap-2 px-4 py-2 sm:px-6"><CircleAlert size={16} className="text-warn mt-0.5 shrink-0" aria-hidden="true" /><span><span className="font-semibold">{s.needs_human.reason}.</span> {s.needs_human.action}.{other && ` ${other} has it.`}{(s.desk_note || s.call_again_at) && <DeskNote r={s} />}</span></p>
      )}
      <Journey s={s} open={open} finish={() => setResuming(true)} />
      {resuming && <ResumeDialog s={s} run={run} busy={busy} onClose={() => setResuming(false)} onDone={(what) => { setResuming(false); setFinished(what) }} />}
      <div className="grid min-h-0 flex-1 xl:grid-cols-[minmax(0,1fr)_27rem]">
        <div className="min-h-0 min-w-0 max-xl:h-[36rem]"><Conversation s={s} run={run} busy={busy} handBack={() => setResuming(true)} /></div>
        <section ref={panel} aria-label="Record" className="bg-card border-line relative min-h-0 min-w-0 max-xl:border-t xl:overflow-y-auto xl:border-l" tabIndex={0}>
          <div className="border-line bg-card sticky top-0 z-20 flex min-h-12 items-end border-b px-5 max-xl:static">
            <Tabs label="Record" value={tab} onChange={setTab} items={[{ key: 'overview', label: 'Overview' }, { key: 'decisions', label: 'Decisions', count: s.decisions.length }, { key: 'receipts', label: 'Receipts', count: s.receipts.length }, { key: 'timeline', label: 'Timeline' }, ...(s.dispute ? [{ key: 'dispute' as const, label: s.dispute.status === 'open' ? 'Dispute' : 'Dispute, decided' }] : [])]} />
          </div>
          <div className="p-5">
            {tab === 'decisions' ? <Decisions items={s.decisions} /> : tab === 'receipts' ? <Receipts items={s.receipts} /> : tab === 'dispute' && s.dispute ? <DisputePanel s={s} run={run} busy={busy} /> : tab === 'timeline' ? <Timeline s={s} /> : <Summary s={s} />}
          </div>
        </section>
      </div>
    </div>
  )
}
