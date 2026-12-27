import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Check, CircleHelp, FileText, OctagonX, PhoneCall, Play, RefreshCw, TriangleAlert, Undo2, X } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { api } from '../api'
import { Bar } from '../charts'
import { dateTime, num, since } from '../labels'
import { MODE, SANDBOX, aheadOfProof, type CheckStatus, type Checks, type Gate, type Mode, type PhoneLine, type Readiness, type Rollout, type Studio as Data } from '../studio'
import { Button, Dialog, Failed, Hint, More, PageHead, Panel, Skeleton, Status, Tag, buttonClass, cx, useToast } from '../ui'

const ICON: Record<CheckStatus, { icon: typeof Check; tone: string; box: string; label: string }> = {
  ok: { icon: Check, tone: 'text-ok', box: 'bg-ok-soft text-ok', label: 'Works' }, warn: { icon: TriangleAlert, tone: 'text-warn', box: 'bg-warn-soft text-warn', label: 'Look at this' },
  fail: { icon: X, tone: 'text-bad', box: 'bg-bad-soft text-bad', label: 'Failed' }, unknown: { icon: CircleHelp, tone: 'text-muted', box: 'bg-canvas-2 text-muted', label: 'Not proven' },
}
const Mark = ({ s }: { s: CheckStatus }) => { const m = ICON[s]; return <span className={cx('grid size-7 shrink-0 place-items-center rounded-md', m.box)}><m.icon size={16} aria-label={m.label} /></span> }

export const CheckList = ({ c }: { c: Checks }) => (
  <ul className="grid gap-x-8 md:grid-cols-2">{c.checks.map((x) => (
    <li key={x.key} className="border-line flex items-start gap-3 border-b py-2.5"><Mark s={x.status} /><span className="min-w-0 flex-1"><span className="flex justify-between gap-3"><span className="text-ink font-medium">{x.label}</span><span className="text-muted text-sm whitespace-nowrap">{x.ms !== null && x.ms > 0 ? `${num(x.ms)} ms` : ''}</span></span><span className="text-muted block text-sm">{x.detail}</span></span></li>
  ))}</ul>
)

export const Coverage = ({ c }: { c: Checks }) => c.coverage.length > 0 && (
  <ul className="grid gap-x-8 md:grid-cols-2">{c.coverage.map((f) => (
    <li key={f.field} title={`Used for: ${f.used}`} className="border-line grid grid-cols-[minmax(0,1fr)_5rem_3.75rem] items-center gap-3 border-b py-2 text-sm"><span className="min-w-0"><span className="text-ink block truncate">{f.label}{!f.required && <span className="text-muted"> optional</span>}</span><span className="text-muted block truncate font-mono text-xs">{f.field}</span></span><Bar value={f.have} max={f.of} tone={f.have === f.of ? 'ok' : f.required ? 'bad' : 'warn'} /><span className="text-right">{f.have}/{f.of}</span></li>
  ))}</ul>
)

/** Rings the owner's own phone, about a practice parcel. Shown only when an account and an approved number exist. */
function TestCall({ v }: { v: PhoneLine }) {
  const toast = useToast()
  const queries = useQueryClient()
  const [number, setNumber] = useState(0)
  const [language, setLanguage] = useState('en')
  const call = useMutation({
    mutationFn: () => api<{ awb: string; status: string }>('/ops/studio/test-call', { body: { number, language } }),
    onSuccess: (r) => { toast(r.status === 'ringing' ? 'The phone should ring now' : 'The provider did not place the call', r.status === 'ringing' ? undefined : 'error'); queries.invalidateQueries({ queryKey: ['studio'] }) },
    onError: (e) => toast(e.message, 'error'),
  })
  return (
    <div className="my-2">
      <div className="flex flex-wrap items-center gap-2">
        <select aria-label="Approved phone" className="field w-auto" value={number} onChange={(e) => setNumber(Number(e.target.value))}>{v.approved.map((n, i) => <option key={n + i} value={i}>Phone {n}</option>)}</select>
        <select aria-label="Language of the call" className="field w-auto" value={language} onChange={(e) => setLanguage(e.target.value)}><option value="en">English</option><option value="hi">Hindi</option><option value="ta">Tamil</option></select>
        <Button small variant="secondary" busy={call.isPending} disabled={!!v.cannot_test} onClick={() => call.mutate()}><PhoneCall size={14} /> Ring this phone</Button>
      </div>
      <p className="text-muted mt-1 text-sm">{v.cannot_test ?? 'A real call about a practice parcel. No customer is involved, and the provider charges for it.'}</p>
    </div>
  )
}

/** The phone line as the server reports it now. It is configuration, so it needs no check to be shown. */
const Phone = ({ v }: { v: PhoneLine }) => (
  <div className="border-line mt-4 flex items-start gap-3 border-t pt-4">
    <span className={cx('grid size-7 shrink-0 place-items-center rounded-md', v.connected ? 'bg-ok-soft text-ok' : 'bg-canvas-2 text-muted')}><PhoneCall size={15} aria-hidden="true" /></span>
    <div className="min-w-0 flex-1">
      <p className="flex flex-wrap items-center justify-between gap-x-3"><span className="text-ink font-medium">Phone line</span><Status tone={v.live ? 'ok' : 'neutral'}>{v.live ? 'Live calls on' : v.connected ? 'Provider connected, live calls held' : 'Browser calls'}</Status></p>
      <p className="text-muted text-sm">{v.live ? `One call after an unanswered reminder, ${v.hours[0]}:00 to ${v.hours[1]}:00, at most ${num(v.daily_limit)} a day. ${num(v.numbers_allowed)} approved ${v.numbers_allowed === 1 ? 'number' : 'numbers'}.` : v.connected ? 'Live calls stay held until every provider request arrives signed. The same conversation runs in the browser, on the demo page.' : 'The full conversation runs in the browser, on the demo page. Real calls need a provider account.'}</p>
      {v.live && v.numbers_allowed > 0 && <TestCall v={v} />}
      <p className="text-muted text-sm">{num(v.phone_calls)} phone {v.phone_calls === 1 ? 'call' : 'calls'} placed, {num(v.browser_calls)} browser {v.browser_calls === 1 ? 'rehearsal' : 'rehearsals'}</p>
    </div>
  </div>
)

const useReadiness = () => useQuery({ queryKey: ['readiness'], queryFn: () => api<Readiness>('/ops/readiness'), staleTime: 60_000 })

const ORDER: Mode[] = ['shadow', 'assisted', 'automated']
const SHORT: Record<Mode, string> = { shadow: 'Recommends only', assisted: 'A person approves', automated: "The customer's yes is enough" }
type Ask = { mode?: Mode; paused?: boolean }

/** The one place that decides how much the agent may do. */
function Control({ d, setAsk }: { d: Data; setAsk: (a: Ask) => void }) {
  const r = d.rollout
  const now = ORDER.indexOf(r.mode)
  const { data: ready } = useReadiness()
  return (
    <section aria-labelledby="rollout" className="on-ink bg-ink text-white">
      <div className="grid lg:grid-cols-[minmax(0,1fr)_17rem]">
        <div className="min-w-0 p-5 sm:p-6">
          <div className="flex flex-wrap items-center gap-3"><h2 id="rollout" className="sign text-lg text-white">Rollout</h2><span className="text-sm text-white/70">{r.at ? `Set by ${r.by}, ${dateTime(r.at)}: ${r.note}` : 'Starting setting'}</span></div>
          <ol className="relative mt-6 grid gap-5 sm:grid-cols-3 sm:gap-0">
            {ORDER.map((m, i) => (
              <li key={m} className="relative max-sm:grid max-sm:grid-cols-[2rem_minmax(0,1fr)] sm:pr-5">
                {i < 2 && <span aria-hidden="true" className={cx('absolute sm:top-[0.875rem] sm:right-0 sm:left-8 sm:h-1 max-sm:top-8 max-sm:bottom-[-1.25rem] max-sm:left-[0.8125rem] max-sm:w-1', i < now && !r.paused ? 'bg-sign' : 'bg-white/20')} />}
                <span aria-hidden="true" className={cx('relative z-10 grid size-7.5 place-items-center rounded-full border-2 text-sm font-bold', i === now ? (r.paused ? 'border-bad-mark bg-bad-mark text-white' : 'border-sign bg-sign text-ink') : i < now && !r.paused ? 'border-sign bg-ink text-sign' : 'bg-ink border-white/30 text-white/70')}>{i === now && r.paused ? <X size={16} /> : i + 1}</span>
                <div className="max-sm:pl-2">
                  <p className="sign mt-2.5 text-xl max-sm:mt-0">{MODE[m].label} {i === now && <span className={cx('ml-1 rounded px-1.5 align-middle font-sans text-xs font-semibold', r.paused ? 'bg-bad-mark text-white' : 'bg-sign text-ink')}>{r.paused ? 'Stopped' : 'Now'}</span>}</p>
                  <p className="text-sm text-white/70">{SHORT[m]}</p>
                  {i === now && m === 'automated' && ready && aheadOfProof(ready) && <p className="mt-2 max-w-52 text-sm text-white">{SANDBOX} <Link to="/studio/report" className="underline underline-offset-2">Why</Link></p>}
                  {i !== now && <button type="button" onClick={() => setAsk({ mode: m })} className="mt-2.5 rounded-md border border-white/30 px-2.5 py-1 text-sm font-medium transition-colors hover:border-white hover:bg-white/10">{i > now ? 'Move up to' : 'Go back to'} {MODE[m].label.toLowerCase()}</button>}
                </div>
              </li>
            ))}
          </ol>
        </div>
        <div className={cx('flex flex-col justify-between gap-4 p-5 sm:p-6', r.paused ? 'bg-bad' : 'bg-ink-2')}>
          <div role={r.paused ? 'status' : undefined}><p className="sign text-lg">{r.paused ? 'The agent is stopped' : 'Emergency stop'}</p><p className="mt-1 text-sm text-white/80">{r.paused ? 'No message or change is sent. Replies go to the desk.' : 'Stops every automatic message and TMS change at once.'}</p></div>
          {r.paused ? <Button key="start" variant="sign" className="h-11" onClick={() => setAsk({ paused: false })}><Play size={16} /> Start again</Button> : <Button key="stop" variant="stop" className="h-11" onClick={() => setAsk({ paused: true })}><OctagonX size={17} /> Stop the agent now</Button>}
        </div>
      </div>
    </section>
  )
}

const TROUBLE = ['Wrong booking', 'Wrong message', 'TMS problem', 'Other']
const FORWARD = ['Cause fixed', 'Planned step', 'Other']

function Change({ d, ask, onClose }: { d: Data; ask: Ask; onClose: () => void }) {
  const [note, setNote] = useState('')
  const [reason, setReason] = useState('')
  const queries = useQueryClient()
  const toast = useToast()
  const r = d.rollout
  const change = useMutation({
    mutationFn: () => api<Rollout>('/ops/rollout', { body: { ...ask, note: note.trim() ? `${why}: ${note.trim()}` : why, base: r.version } }),
    onSuccess: (x) => { toast(x.paused ? 'The agent is stopped' : `The agent now runs in ${MODE[x.mode].label.toLowerCase()} mode`); queries.invalidateQueries({ queryKey: ['studio'] }); queries.invalidateQueries({ queryKey: ['readiness'] }); onClose() },
  })
  const looser = (!!ask.mode && ORDER.indexOf(ask.mode) > ORDER.indexOf(r.mode)) || ask.paused === false
  const reasons = looser ? FORWARD : TROUBLE
  const why = reason || reasons[0]
  return (
    <Dialog title={ask.paused ? 'Stop the agent now?' : ask.paused === false ? 'Start the agent again?' : `Change to ${MODE[ask.mode!].label.toLowerCase()}?`} onClose={onClose}>
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); change.mutate() }}>
        <p>{ask.paused ? 'Replies go to the desk. STOP is still obeyed, and a change already sent is still followed up.' : ask.mode ? MODE[ask.mode].text : `The agent goes back to ${MODE[r.mode].label.toLowerCase()} mode.`}</p>
        {looser && <p className="text-muted text-sm">The pre-deployment checks run first. If one fails, nothing changes.</p>}
        <fieldset><legend className="text-ink mb-1.5 font-medium">Why</legend>
          <div className="grid grid-cols-2 gap-2">{reasons.map((x) => <label key={x} className={cx('flex min-h-10 cursor-pointer items-center gap-2.5 rounded-md border px-3 transition-colors', why === x ? 'border-ink-3 text-ink font-medium' : 'border-line hover:border-line-2')}><input type="radio" name="why" className="accent-ink size-4 shrink-0" checked={why === x} onChange={() => setReason(x)} />{x}</label>)}</div>
        </fieldset>
        <label className="block"><span className="text-ink mb-1 block font-medium">Note <span className="text-muted font-normal">optional</span></span><input className="field" maxLength={250} value={note} onChange={(e) => setNote(e.target.value)} /></label>
        {change.error && <p role="alert" className="text-bad">{change.error.message}</p>}
        <Button type="submit" variant={ask.paused ? 'stop' : 'primary'} busy={change.isPending} className="w-full">{ask.paused ? 'Stop the agent' : looser ? 'Check and change' : 'Change'}</Button>
      </form>
    </Dialog>
  )
}

/** What has been proven before the agent gets more freedom. */
function Proof() {
  const queries = useQueryClient()
  const toast = useToast()
  const { data } = useReadiness()
  // The run this browser saw last. The server keeps none, so the tab remembers it through a reload.
  const [last, setLast] = useState<Gate | null>(() => JSON.parse(sessionStorage.getItem('gate') ?? 'null'))
  const gate = useMutation({ mutationFn: () => api<Gate>('/ops/studio/gate', { method: 'POST' }), onSuccess: (g) => { setLast(g); sessionStorage.setItem('gate', JSON.stringify(g)); queries.invalidateQueries({ queryKey: ['studio'] }); queries.invalidateQueries({ queryKey: ['readiness'] }) }, onError: (e) => toast(e.message, 'error') })
  const ran = last?.items.find((i) => i.key === 'suite')?.detail.match(/^(\d+) of (\d+)/)
  const here = data?.live?.summary && !(ran && last!.at > data.live.at) ? [data.live.summary.passed, data.live.summary.total] : ran && [Number(ran[1]), Number(ran[2])]
  const rows = [
    { key: 'pilot', label: 'Pilot conversations', v: data?.offline?.pilot && [data.offline.pilot.passed, data.offline.pilot.total] },
    { key: 'hard', label: 'Hard cases, this release', v: data?.offline?.summary && [data.offline.summary.passed, data.offline.summary.total] },
    { key: 'live', label: 'Hard cases, on this server', v: here },
  ]
  return (
    <Panel title="Validation" note="simulated" action={<Link to="/lab" className="text-ink inline-flex items-center gap-1 text-sm font-medium hover:underline">Agent Lab <ArrowRight size={14} /></Link>}>
      {!data ? <Skeleton className="h-32" /> : (
        <ul className="space-y-3.5">{rows.map((x) => <li key={x.key}><span className="flex justify-between gap-3"><span className="text-ink">{x.label}</span><span className={x.v ? 'text-ink font-medium' : 'text-muted text-sm'}>{x.v ? `${num(x.v[0])} / ${num(x.v[1])}` : 'Not run yet'}</span></span><span className="mt-1.5 block"><Bar value={x.v ? x.v[0] : 0} max={x.v ? x.v[1] : 1} tone={x.v && x.v[0] === x.v[1] ? 'ok' : 'warn'} /></span></li>)}</ul>
      )}
      <div className="border-line mt-5 border-t pt-4">
        {last && (
          <ul className="mb-4 space-y-1.5" aria-label="Pre-deployment checks">{last.items.map((x) => <li key={x.key} className="flex gap-2 text-sm">{x.ok ? <Check size={15} className="text-ok mt-0.5 shrink-0" aria-label="Passed" /> : <X size={15} className="text-bad mt-0.5 shrink-0" aria-label="Failed" />}<span><span className="text-ink font-medium">{x.label}</span> <span className="text-muted">{x.detail}</span></span></li>)}</ul>
        )}
        <div className="flex flex-wrap items-center gap-3"><Button busy={gate.isPending} onClick={() => gate.mutate()}>{gate.isPending ? 'Running…' : 'Run pre-deployment checks'}</Button>{last && <Tag tone={last.ok ? 'ok' : 'bad'}>{last.ok ? 'Technical checks passed' : 'Blocked until these pass'}</Tag>}</div>
        {last && <p className="text-muted mt-2 text-sm">Run {dateTime(last.at)}. Whether the agent may run alone is in the <Link to="/studio/report" className="text-ink font-medium underline">Readiness report</Link>.</p>}
      </div>
    </Panel>
  )
}

export default function Studio() {
  const queries = useQueryClient()
  const toast = useToast()
  const [ask, setAsk] = useState<Ask | null>(null)
  const { data: d, error, isPending, refetch } = useQuery({ queryKey: ['studio'], queryFn: () => api<Data>('/ops/studio'), refetchInterval: 20_000 })
  const run = useMutation({ mutationFn: () => api<Checks>('/ops/studio/checks', { method: 'POST' }), onSuccess: () => { queries.invalidateQueries({ queryKey: ['studio'] }); queries.invalidateQueries({ queryKey: ['readiness'] }) }, onError: (e) => toast(e.message, 'error') })
  const head = <PageHead title="FDE Studio"><Link to="/studio/report" className={buttonClass('secondary', true)}><FileText size={14} /> Readiness report</Link></PageHead>
  if (error && !d) return <>{head}<div className="p-6"><Failed error={error} retry={refetch} /></div></>
  if (isPending) return <>{head}<Skeleton className="h-56" /><div className="p-6"><Skeleton className="h-72" /></div></>
  const c = d.checks
  const works = c?.checks.filter((x) => x.status === 'ok').length ?? 0
  const rec = d.recommendations
  const recommended = Object.values(rec).some(Boolean)
  // What has nothing to show shares one line in place of an empty card each.
  const quiet = [!d.history.length && 'rollout changes', !d.errors.length && 'TMS failures', !recommended && 'recommendations'].filter((x) => x !== false)
  const strict = (m: Mode) => ORDER.indexOf(m) < ORDER.indexOf(d.rollout.mode)
  return (
    <>
      {head}
      <Control d={d} setAsk={setAsk} />
      <div className="grid items-start gap-4 p-4 sm:p-6 xl:grid-cols-3 [&>*]:min-w-0">
        <div className="grid gap-4 md:grid-cols-2 xl:col-span-2 [&>*]:min-w-0">
        <Panel className="md:col-span-2" title="Integration health" note={c ? `${works} of ${c.checks.length} work, checked ${since(c.at)}${c.live ? '' : ' on a local test TMS'}` : 'not checked yet'} action={<Button small variant={c ? 'secondary' : 'sign'} busy={run.isPending} onClick={() => run.mutate()}><RefreshCw size={14} className={run.isPending ? 'animate-spin' : ''} /> {run.isPending ? 'Checking' : 'Check now'}</Button>}>
          {c ? (
            <>
              <CheckList c={c} />
              <dl className="mt-4 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-3">{([['Last accepted change', c.last_write], ['Feed last read', c.last_sync], ['Last webhook', c.last_webhook]] as const).map(([k, v]) => <div key={k}><dt className="text-muted text-xs">{k}</dt><dd className="text-ink">{v ? dateTime(v) : 'None yet'}</dd></div>)}</dl>
              {c.coverage.length > 0 && <More className="border-line mt-4 border-t pt-3" label={`Field mapping, ${c.coverage.filter((f) => f.have === f.of).length} of ${c.coverage.length} fields always filled`}><Coverage c={c} /></More>}
            </>
          ) : <p className="text-muted py-6 text-center">Reads two pages of the feed, one shipment and one pincode. No shipment is changed.</p>}
          <Phone v={d.voice} />
        </Panel>
        {d.history.length > 0 && <Panel className={cx(!d.errors.length && 'md:col-span-2')} title="Rollback" note={`${d.history.length} ${d.history.length === 1 ? 'change' : 'changes'}`}>
          <ol className="divide-line max-h-80 divide-y overflow-y-auto" tabIndex={0} aria-label="Rollout changes">{d.history.map((h) => (
              <li key={h.version} className="flex items-center justify-between gap-3 py-2 text-sm"><span className="min-w-0"><span className="text-ink block font-medium">{h.from.paused !== h.paused ? (h.paused ? 'Stopped' : 'Started again') : `${MODE[h.from.mode].label} → ${MODE[h.mode].label}`}</span><span className="text-muted block truncate">{h.note} · {h.by}, {dateTime(h.at!)}</span></span>{h.from.mode !== h.mode && h.from.mode !== d.rollout.mode && <Button small onClick={() => setAsk({ mode: h.from.mode })}><Undo2 size={13} /> {MODE[h.from.mode].label}</Button>}</li>
            ))}</ol>
        </Panel>}
        {d.errors.length > 0 && <Panel className={cx(!d.history.length && 'md:col-span-2')} title="TMS failures" note="after all retries">
          <ul className="divide-line max-h-80 divide-y overflow-y-auto" tabIndex={0} aria-label="Failures">{d.errors.map((e, i) => <li key={i} className="py-2 text-sm"><span className="flex justify-between gap-3"><span className="text-ink font-mono text-xs leading-5">{e.call}</span><span className="text-muted whitespace-nowrap">{dateTime(e.at)}</span></span><span className="text-bad">{e.problem}</span></li>)}</ul>
        </Panel>}
        {recommended && <Panel className="md:col-span-2" title="Recommendations" note="shadow and assisted">
            <dl className="grid grid-cols-2 gap-x-6 sm:grid-cols-3 text-sm">{([['Waiting', rec.open], ['Approved', rec.approved], ['Rejected', rec.rejected], ['Desk agreed', rec.agreed], ['Desk disagreed', rec.disagreed], ['Withdrawn', rec.superseded]] as const).map(([k, v]) => <div key={k} className="border-line flex justify-between border-b py-2"><dt>{k === 'Waiting' ? <Link to="/queue?view=approval" className="text-ink font-medium hover:underline">{k}</Link> : k}</dt><dd className="text-ink font-medium">{num(v)}</dd></div>)}</dl>
        </Panel>}
        {quiet.length > 0 && <p className="bg-card border-line text-body flex items-center gap-2 rounded-lg border px-4 py-3 sm:px-5 md:col-span-2"><Check size={16} className="text-ok shrink-0" aria-hidden="true" />No {quiet.length > 1 ? `${quiet.slice(0, -1).join(', ')} or ${quiet.at(-1)}` : quiet[0]}</p>}
        </div>
        <div className="grid gap-4 [&>*]:min-w-0">
        <Proof />
        <Panel title="Policy by brand" action={<Hint left>A brand's playbook can only be stricter than the rollout. Evaluation and demo chats run in their own test tenants and stay automated.</Hint>}>
          <ul className="divide-line -my-1 divide-y">{d.brands.map((b) => <li key={b.name}><Link to={`/playbooks?brand=${encodeURIComponent(b.name)}`} className="group flex items-center gap-3 py-1.5 text-sm"><span className="text-ink min-w-0 flex-1 truncate group-hover:underline">{b.name}</span><span className="text-muted">v{b.version}</span><span className="w-24">{strict(b.mode) ? <Status tone="info">{MODE[b.mode].label}</Status> : <Status tone="neutral">Follows</Status>}</span></Link></li>)}</ul>
        </Panel>
        </div>
      </div>
      {ask && <Change d={d} ask={ask} onClose={() => setAsk(null)} />}
    </>
  )
}
