import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, CircleHelp, FileText, OctagonX, TriangleAlert, X } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { api } from '../api'
import { dateTime, num, since } from '../labels'
import { MODE, type CheckStatus, type Checks, type Gate, type Mode, type Rollout, type Studio as Data } from '../studio'
import { Bar, Button, Dialog, Failed, PageHead, Section, Skeleton, Tag, cx, useToast } from '../ui'

const ICON: Record<CheckStatus, { icon: typeof Check; tone: string; label: string }> = {
  ok: { icon: Check, tone: 'text-teal', label: 'Works' }, warn: { icon: TriangleAlert, tone: 'text-amber', label: 'Look at this' }, fail: { icon: X, tone: 'text-red', label: 'Failed' }, unknown: { icon: CircleHelp, tone: 'text-muted', label: 'Not proven' },
}
export const Mark = ({ s }: { s: CheckStatus }) => { const m = ICON[s]; return <span className={cx('inline-flex items-center gap-1.5 whitespace-nowrap', m.tone)}><m.icon size={15} aria-hidden="true" /> {m.label}</span> }

export function CheckTable({ c }: { c: Checks }) {
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Integration checks">
      <table className="w-full min-w-[38rem] text-left"><tbody className="divide-line border-line divide-y border-y">{c.checks.map((x) => (
        <tr key={x.key}><th scope="row" className="text-ink w-44 py-2 pr-3 font-medium">{x.label}</th><td className="w-32 px-3 py-2"><Mark s={x.status} /></td><td className="px-3 py-2">{x.detail}</td><td className="text-muted py-2 pl-3 text-right whitespace-nowrap">{x.ms !== null && x.ms > 0 && `${num(x.ms)} ms`}</td></tr>
      ))}</tbody></table>
    </div>
  )
}

export function Coverage({ c }: { c: Checks }) {
  if (!c.coverage.length) return null
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Field coverage">
      <table className="w-full min-w-[38rem] text-left"><thead className="text-muted text-xs"><tr className="border-line border-b"><th className="py-2 pr-3 font-medium">Field we use</th><th className="px-3 py-2 font-medium">In the TMS</th><th className="px-3 py-2 font-medium">Used for</th><th className="w-44 py-2 pl-3 font-medium">Filled in</th></tr></thead>
        <tbody className="divide-line divide-y">{c.coverage.map((f) => (
          <tr key={f.field}><th scope="row" className="text-ink py-1.5 pr-3 font-normal">{f.label}{!f.required && <span className="text-muted"> (optional)</span>}</th><td className="px-3 py-1.5 font-mono text-xs">{f.field}</td><td className="text-muted px-3 py-1.5">{f.used}</td><td className="py-1.5 pl-3"><span className="flex items-center gap-2"><Bar value={f.have} max={f.of} tone={f.have === f.of ? 'teal' : f.required ? 'red' : 'amber'} /><span className="w-16 text-right">{f.have}/{f.of}</span></span></td></tr>
        ))}</tbody></table>
    </div>
  )
}

function RolloutPanel({ d }: { d: Data }) {
  const [ask, setAsk] = useState<{ mode?: Mode; paused?: boolean } | null>(null)
  const [note, setNote] = useState('')
  const queries = useQueryClient()
  const toast = useToast()
  const r = d.rollout
  const order: Mode[] = ['shadow', 'assisted', 'automated']
  const gate = useMutation({ mutationFn: () => api<Gate>('/ops/studio/gate', { method: 'POST' }), onSuccess: () => queries.invalidateQueries({ queryKey: ['studio'] }), onError: (e) => toast(e.message, 'error') })
  const change = useMutation({
    mutationFn: () => api<Rollout>('/ops/rollout', { body: { ...ask, note: note.trim(), base: r.version } }),
    onSuccess: (x) => { toast(x.paused ? 'The agent is stopped' : `The agent now runs in ${MODE[x.mode].label.toLowerCase()} mode`, 'ok'); setAsk(null); setNote(''); queries.invalidateQueries({ queryKey: ['studio'] }) },
  })
  const looser = !!ask && ((!!ask.mode && order.indexOf(ask.mode) > order.indexOf(r.mode)) || ask.paused === false)
  const tighter = d.brands.filter((b) => order.indexOf(b.mode) < order.indexOf(r.mode))
  const rec = d.recommendations
  const judged = rec.agreed + rec.disagreed
  return (
    <Section title="Rollout" note="The mode applies to all pilot shipments. A brand's playbook can only be stricter. Evaluation and public demo chats run in their own test tenants and stay automated.">
      {r.paused && <p role="status" className="bg-red-soft text-red mb-4 flex flex-wrap items-center justify-between gap-3 rounded-md px-4 py-3 font-medium"><span className="flex items-center gap-2"><OctagonX size={17} /> The agent is stopped. No automatic message or change is sent. Every reply goes to the desk.</span><Button onClick={() => setAsk({ paused: false })}>Start again</Button></p>}
      <ol className="grid gap-3 md:grid-cols-3">{order.map((m, i) => {
        const on = r.mode === m
        return (
          <li key={m} className={cx('flex flex-col rounded-md border p-4', on ? 'border-ink bg-paper' : 'border-line')}>
            <p className="text-ink flex items-center justify-between font-semibold">{i + 1}. {MODE[m].label}{on && <Tag tone={r.paused ? 'red' : 'teal'}>{r.paused ? 'Stopped' : 'Now'}</Tag>}</p>
            <p className="text-muted mt-1 mb-3 text-[0.8125rem]">{MODE[m].text}</p>
            {!on && <Button className="mt-auto self-start" onClick={() => setAsk({ mode: m })}>{i > order.indexOf(r.mode) ? 'Move up to' : 'Go back to'} {MODE[m].label.toLowerCase()}</Button>}
          </li>
        )
      })}</ol>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        {!r.paused && <Button variant="danger" onClick={() => setAsk({ paused: true })}><OctagonX size={15} /> Stop the agent now</Button>}
        <Button busy={gate.isPending} onClick={() => gate.mutate()}>Run pre-deployment checks</Button>
        {r.at && <span className="text-muted text-[0.8125rem]">Set by {r.by}, {dateTime(r.at)}: {r.note}</span>}
      </div>
      {gate.data && (
        <div className="border-line mt-4 rounded-md border px-4 py-3"><p className={cx('font-medium', gate.data.ok ? 'text-teal' : 'text-red')}>{gate.data.ok ? 'All checks passed. The agent may be given more freedom.' : 'Some checks failed. More freedom is blocked until they pass.'}</p>
          <ul className="mt-2 space-y-1">{gate.data.items.map((x) => <li key={x.key} className="flex gap-2">{x.ok ? <Check size={15} className="text-teal mt-0.5 shrink-0" aria-label="Passed" /> : <X size={15} className="text-red mt-0.5 shrink-0" aria-label="Failed" />}<span><span className="text-ink">{x.label}.</span> {x.detail}</span></li>)}</ul></div>
      )}
      <dl className="mt-6 grid gap-x-10 gap-y-3 sm:grid-cols-2">
        <div><dt className="text-ink font-medium">Recommendations</dt><dd className="text-muted">{Object.values(rec).some(Boolean) ? <>Shadow: the desk agreed with {num(rec.agreed)} of {num(judged)} judged. Assisted: {num(rec.approved)} approved, {num(rec.rejected)} rejected. <Link to="/queue?view=approval" className="text-teal font-medium hover:underline">{num(rec.open)} waiting</Link></> : 'None yet. They appear in shadow and assisted mode.'}</dd></div>
        <div><dt className="text-ink font-medium">Stricter brands</dt><dd className="text-muted">{tighter.length ? tighter.map((b) => `${b.name} (${MODE[b.mode].label.toLowerCase()})`).join(', ') : 'None. All brands follow the pilot mode.'} <Link to="/playbooks" className="text-teal font-medium hover:underline">Playbooks</Link></dd></div>
      </dl>
      {d.history.length > 0 && <details className="mt-5"><summary className="text-ink cursor-pointer font-medium">History ({d.history.length})</summary><ol className="divide-line mt-2 divide-y">{d.history.map((h) => <li key={h.version} className="py-2"><span className="text-ink">{h.from.paused !== h.paused ? (h.paused ? 'Stopped the agent' : 'Started the agent') : `${MODE[h.from.mode].label} to ${MODE[h.mode].label.toLowerCase()}`}</span><span className="text-muted">. {h.note}. {h.by}, {dateTime(h.at!)}</span></li>)}</ol></details>}
      {ask && (
        <Dialog title={ask.paused ? 'Stop the agent now?' : ask.paused === false ? 'Start the agent again?' : `Change to ${MODE[ask.mode!].label.toLowerCase()} mode?`} onClose={() => { setAsk(null); change.reset() }}>
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); change.mutate() }}>
            <p>{ask.paused ? 'No automatic message, reminder or TMS change is sent from now on. Replies go to the desk. STOP is still obeyed. A change that was already sent is still followed up.' : ask.mode ? MODE[ask.mode].text : 'The agent goes back to the mode it had.'}</p>
            {looser && <p className="text-muted">The pre-deployment checks run first. If one fails, nothing changes.</p>}
            <label className="block"><span className="text-ink mb-1 block font-medium">Why</span><input className="field" required minLength={3} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} /></label>
            {change.error && <p role="alert" className="text-red">{change.error.message}</p>}
            <Button type="submit" variant={ask.paused ? 'danger' : 'primary'} busy={change.isPending} className="w-full">{ask.paused ? 'Stop the agent' : looser ? 'Check and change' : 'Change'}</Button>
          </form>
        </Dialog>
      )}
    </Section>
  )
}

export default function Studio() {
  const queries = useQueryClient()
  const toast = useToast()
  const { data: d, error, isPending, refetch } = useQuery({ queryKey: ['studio'], queryFn: () => api<Data>('/ops/studio'), refetchInterval: 20_000 })
  const run = useMutation({ mutationFn: () => api<Checks>('/ops/studio/checks', { method: 'POST' }), onSuccess: () => queries.invalidateQueries({ queryKey: ['studio'] }), onError: (e) => toast(e.message, 'error') })
  const head = <PageHead title="FDE Studio" sub="Connect it, prove it, then let it do more."><Link to="/studio/report" className="border-line-2 bg-card text-ink hover:border-ink-3 hover:bg-paper inline-flex h-9 items-center gap-1.5 rounded-md border px-3.5 font-medium"><FileText size={14} /> Readiness report</Link></PageHead>
  if (error && !d) return <>{head}<div className="p-6"><Failed error={error} retry={refetch} /></div></>
  if (isPending) return <>{head}<div className="space-y-6 p-6"><Skeleton className="h-52" /><Skeleton className="h-72" /></div></>
  const c = d.checks
  return (
    <>
      {head}
      <div className="max-w-6xl space-y-12 px-4 py-6 sm:px-6">
        <RolloutPanel d={d} />
        <Section title="Integration" note={c ? `Checked ${since(c.at)} by ${c.by}${c.live ? '' : ', against a local test TMS'}. A tick means the call was made then and worked.` : 'Nothing has been checked yet.'} action={<Button variant={c ? 'secondary' : 'primary'} busy={run.isPending} onClick={() => run.mutate()}>{run.isPending ? 'Checking…' : 'Check now'}</Button>}>
          {c ? (
            <div className="space-y-7">
              <CheckTable c={c} />
              <p className="text-muted text-[0.8125rem]">Last change the TMS accepted: {c.last_write ? dateTime(c.last_write) : 'none yet'}. Whole feed last read: {c.last_sync ? dateTime(c.last_sync) : 'not yet'}. Last webhook event: {c.last_webhook ? dateTime(c.last_webhook) : 'none'}. Keys are never shown here or sent to the browser.</p>
              <div><h3 className="text-ink mb-1 font-semibold">Field mapping</h3><p className="text-muted mb-2 text-[0.8125rem]">Counted in the rows the check just read.</p><Coverage c={c} /></div>
            </div>
          ) : <p className="border-line text-muted border-y py-4">Run the checks to read two pages of the feed, one shipment and one pincode. No shipment is changed.</p>}
        </Section>
        <Section title="Recent TMS failures" note="Calls that got no usable answer after all retries.">
          {d.errors.length ? <ul className="divide-line border-line divide-y border-y">{d.errors.map((e, i) => <li key={i} className="grid grid-cols-[10rem_minmax(0,1fr)_auto] gap-4 py-2 max-sm:grid-cols-1 max-sm:gap-0"><span className="text-ink font-mono text-xs leading-5">{e.call}</span><span>{e.problem}</span><span className="text-muted">{dateTime(e.at)}</span></li>)}</ul> : <p className="border-line text-muted border-y py-4">None recorded.</p>}
        </Section>
      </div>
    </>
  )
}
