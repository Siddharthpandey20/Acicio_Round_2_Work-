import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, Play, RotateCcw, Send, X } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { api, type Lang } from '../api'
import { LANG, REASON, SLOT, dateTime, day, num } from '../labels'
import type { CaseResult, Comparison, Drill, LabHome, PilotTrace, Run, SimTrace } from '../studio'
import { TraceView } from '../trace'
import { Bar, Button, Empty, Failed, PageHead, Section, Skeleton, Tabs, Tag, cx, useToast } from '../ui'

const GOLD: Record<string, string> = {
  reattempt: 'Book the right day and slot', address_update: 'Correct the address', rto: 'Confirm a return', prepaid: 'Switch to prepaid', opt_out: 'Stop on request',
  no_reply: 'One reminder, then the desk', no_promise: 'Refuse discounts', redirect: 'Steer back to delivery', close_politely: 'End abuse politely',
}
const PART: Record<string, string> = { agent: 'policy and replies', rules: 'language rules', prompt: 'prompt', model: 'model', dataset: 'test cases' }
/** The offline run of the version that is live now, else the newest one with pilot results. */
const release = (home: LabHome) => home.runs.find((r) => r.pilot && r.versions.rules === home.versions.rules && r.versions.agent === home.versions.agent) ?? home.runs.find((r) => r.label === 'This release') ?? home.runs[0]
const name = (r: Run) => `${r.label}${r.versions.commit ? ` (${r.versions.commit})` : ''}, ${dateTime(r.at)}`

const Score = ({ label, value, note, bad }: { label: string; value: string; note?: string; bad?: boolean }) => (
  <div className="flex justify-between gap-6 py-2"><dt>{label}{note && <span className="text-muted block text-xs">{note}</span>}</dt><dd className={cx('text-right font-medium whitespace-nowrap', bad ? 'text-red' : 'text-ink')}>{value}</dd></div>
)
const upper = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)
const part = ([a, b]: [number, number]) => `${num(a)} of ${num(b)}`

function Results({ home, run }: { home: LabHome; run: Run }) {
  const [category, setCategory] = useState('')
  const [open, setOpen] = useState<string | null>(null)
  const { data, isPending, error, refetch } = useQuery({ queryKey: ['lab-run', run.id], queryFn: () => api<Run & { results: CaseResult[] }>(`/ops/lab/runs/${run.id}`), staleTime: Infinity })
  const s = run.summary!
  const p = run.pilot
  const now = (['agent', 'rules', 'prompt'] as const).every((k) => run.versions[k] === home.versions[k])
  const shown = (data?.results ?? []).filter((r) => !category || (category === 'failed' ? !r.ok : r.category === category))
  const chosen = data?.results.find((r) => r.id === open)
  return (
    <div className="space-y-10">
      <div className="grid gap-x-12 gap-y-8 lg:grid-cols-2 [&>*]:min-w-0">
        <Section title="Hard cases we wrote" note={`Synthetic. ${run.use_model ? 'Rules and the language model.' : 'Rules only, the language model was not asked.'}`}>
          <p className="text-ink text-[1.75rem] leading-none font-semibold">{s.passed} of {s.total}</p>
          <p className="mt-1.5 flex flex-wrap items-center gap-2">passed {now ? <Tag tone="teal">Same version as the live agent</Tag> : <Tag>Older version</Tag>}</p>
          <ul className="mt-4 space-y-1">
            {Object.entries(s.by_category).map(([k, [ok, n]]) => (
              <li key={k}><button type="button" aria-pressed={category === k} onClick={() => setCategory(category === k ? '' : k)} className={cx('hover:bg-paper -mx-2 grid w-[calc(100%+1rem)] grid-cols-[12rem_1fr_3rem] items-center gap-3 rounded px-2 py-1 text-left max-sm:grid-cols-[1fr_3rem]', category === k && 'bg-paper-2')}>
                <span className="text-ink">{home.categories[k] ?? k}</span><span className="max-sm:hidden"><Bar value={ok} max={n} tone={ok === n ? 'teal' : 'amber'} /></span><span className={cx('text-right', ok < n && 'text-red font-medium')}>{ok}/{n}</span>
              </button></li>
            ))}
          </ul>
        </Section>
        {p ? (
          <Section title="Dellivery's 300 pilot conversations" note={`Scored by what reached the simulated TMS. ${Math.round(p.faults.before * 100)}% of calls failed before the change and ${Math.round(p.faults.after * 100)}% after it, on purpose.`}>
            <p className="text-ink text-[1.75rem] leading-none font-semibold">{p.passed} of {p.total}</p>
            <p className="text-muted mt-1.5">ended with exactly the expected change. They are templated, so real customers will be harder.</p>
            <dl className="divide-line mt-3 divide-y">
              <Score label="Language" value={part(p.accuracy.language)} /><Score label="Day and slot" value={`${part(p.accuracy.day)}, ${part(p.accuracy.slot)}`} /><Score label="Address and pincode" value={`${part(p.accuracy.address)}, ${part(p.accuracy.pincode)}`} />
              <Score label="Said “booked” without a booking" value={num(p.false_confirmations)} bad={p.false_confirmations > 0} />
              <Score label="Returns nobody asked for" value={num(p.unsafe_returns)} bad={p.unsafe_returns > 0} />
              <Score label="Double bookings" value={num(p.double_bookings)} bad={p.double_bookings > 0} />
              {p.privacy && <Score label="Private details left in the model's text" value={part([p.privacy.leaks, p.privacy.messages])} bad={p.privacy.leaks > 0} />}
              <Score label="Time to answer" value={`${p.ms_median} ms median, ${p.ms_p95} ms at 95%`} note="Without network or model time" />
            </dl>
          </Section>
        ) : (
          <Section title="Speed and cost of this run">
            <dl className="divide-line divide-y">
              <Score label="Time to answer" value={`${s.ms_median} ms median, ${s.ms_slowest} ms slowest`} note={run.use_model ? 'Includes the model' : 'Without network or model time'} />
              <Score label="Language model calls" value={num(s.model_calls)} note={s.model_failed ? `${num(s.model_failed)} failed, rules answered` : undefined} />
              <Score label="Model cost" value={`₹${s.cost_inr}`} note="Token usage at the configured price" />
              <Score label="Calls to the real TMS" value="0" note="The simulator has no connection to it" />
            </dl>
            <p className="text-muted mt-3 text-[0.8125rem]">The 300 pilot conversations are measured offline for each release. Pick an offline run to see them.</p>
          </Section>
        )}
      </div>
      <Section title={category === 'failed' ? 'Failed cases' : category ? home.categories[category] : 'All cases'} note="Open a case to replay it step by step." action={s.failed.length > 0 && <Button className="h-8" onClick={() => setCategory(category === 'failed' ? '' : 'failed')}>{category === 'failed' ? 'Show all' : `Show ${s.failed.length} failed`}</Button>}>
        {error ? <Failed error={error} retry={refetch} /> : isPending ? <Skeleton className="h-60" /> : (
          <div className={cx('grid items-start gap-x-8 gap-y-6', chosen && 'lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]')}>
            <ul className="divide-line border-line divide-y border-y">{shown.map((r) => (
              <li key={r.id}><button type="button" aria-expanded={open === r.id} onClick={() => setOpen(open === r.id ? null : r.id)} className={cx('hover:bg-paper grid w-full grid-cols-[4.5rem_minmax(0,1fr)_auto] items-center gap-3 px-2 py-2 text-left -outline-offset-2', open === r.id && 'bg-paper-2')}>
                <span className="text-muted font-mono text-xs">{r.id}</span><span className="text-ink">{r.title}</span>{r.ok ? <Tag tone="teal">Passed</Tag> : <Tag tone="red">Failed</Tag>}
              </button></li>
            ))}</ul>
            {chosen && <div className="border-line bg-paper/60 rounded-md border p-4 lg:sticky lg:top-4 lg:max-h-[calc(100dvh-2rem)] lg:overflow-y-auto" tabIndex={0} role="region" aria-label={`Replay of ${chosen.id}`}>
              <div className="mb-3 flex items-start justify-between gap-3"><div><h3 className="text-ink font-semibold">{chosen.title}</h3><p className="text-muted text-[0.8125rem]">{REASON[chosen.reason]}, {LANG[chosen.language]}</p></div><Button variant="ghost" aria-label="Close replay" className="px-2" onClick={() => setOpen(null)}><X size={16} /></Button></div>
              <TraceView t={chosen} checks={chosen.checks} />
            </div>}
          </div>
        )}
      </Section>
    </div>
  )
}

function Compare({ home }: { home: LabHome }) {
  const [oldId, setOld] = useState((home.runs.find((r) => r.label === 'Previous release') ?? home.runs[1])?.id ?? '')
  const [newId, setNew] = useState(release(home)?.id ?? '')
  const a = home.runs.find((r) => r.id === oldId)
  const b = home.runs.find((r) => r.id === newId)
  const { data: c, error, refetch } = useQuery({ queryKey: ['lab-compare', oldId, newId], queryFn: () => api<Comparison>(`/ops/lab/compare?old=${oldId}&new=${newId}`), enabled: !!a && !!b })
  if (home.runs.length < 2) return <Empty title="Two finished runs are needed">Run the cases above, then come back.</Empty>
  const title = (id: string) => home.cases.find((x) => x.id === id)?.title ?? id
  const pick = (value: string, set: (v: string) => void, label: string) => (
    <label className="block min-w-0"><span className="text-ink mb-1 block font-medium">{label}</span><select className="field" value={value} onChange={(e) => set(e.target.value)}>{home.runs.map((r) => <option key={r.id} value={r.id}>{name(r)}</option>)}</select></label>
  )
  const List = ({ ids, tone, empty }: { ids: string[]; tone: 'teal' | 'red'; empty: string }) => ids.length ? <ul className="divide-line border-line divide-y border-y">{ids.map((id) => <li key={id} className="flex items-center gap-3 py-2">{tone === 'teal' ? <ArrowUp size={15} className="text-teal shrink-0" aria-hidden="true" /> : <ArrowDown size={15} className="text-red shrink-0" aria-hidden="true" />}<span className="text-muted w-14 font-mono text-xs">{id}</span><span className="text-ink">{title(id)}</span></li>)}</ul> : <p className="border-line text-muted border-y py-3">{empty}</p>
  const row = (label: string, f: (r: Run) => string) => <tr><th scope="row" className="py-2 pr-3 font-normal">{label}</th><td className="text-ink px-3 py-2">{a && f(a)}</td><td className="text-ink px-3 py-2">{b && f(b)}</td></tr>
  return (
    <div className="space-y-8">
      <div className="grid max-w-3xl gap-4 sm:grid-cols-2">{pick(oldId, setOld, 'Older run')}{pick(newId, setNew, 'Newer run')}</div>
      {error ? <Failed error={error} retry={refetch} /> : !c ? <Skeleton className="h-60" /> : (
        <>
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Run comparison">
            <table className="w-full max-w-3xl min-w-[34rem] text-left"><thead className="text-muted text-xs"><tr className="border-line border-b"><th className="py-2 pr-3 font-medium">Measured</th><th className="px-3 py-2 font-medium">Older</th><th className="px-3 py-2 font-medium">Newer</th></tr></thead>
              <tbody className="divide-line divide-y">
                {row('Hard cases passed', (r) => part([r.summary!.passed, r.summary!.total]))}
                {row('Pilot conversations passed', (r) => r.pilot ? part([r.pilot.passed, r.pilot.total]) : 'Not measured')}
                {row('Language model', (r) => r.versions.model ?? 'Not used')}
                {row('Prompt, rules, policy', (r) => [r.versions.prompt ?? 'none', r.versions.rules, r.versions.agent].join(' · '))}
                {row('Test cases', (r) => r.versions.dataset)}
              </tbody></table>
          </div>
          <p>{num(c.compared)} results compared. {c.changed.length ? `Changed between the two: ${c.changed.map((k) => PART[k]).join(', ')}.` : 'Both used the same version.'}</p>
          <div className="grid gap-8 lg:grid-cols-2 [&>*]:min-w-0">
            <Section title={`Improved (${c.improved.length})`}><List ids={c.improved} tone="teal" empty="Nothing improved." /></Section>
            <Section title={`Regressed (${c.regressed.length})`}><List ids={c.regressed} tone="red" empty="Nothing regressed." /></Section>
          </div>
          <p className="text-muted max-w-2xl text-[0.8125rem]">We add a case when we find a failure, so newer versions have seen these cases and older ones have not. The comparison shows what was fixed. It does not predict how new customers will be read.</p>
        </>
      )}
    </div>
  )
}

function Try({ home }: { home: LabHome }) {
  const [form, setForm] = useState({ reason: 'CUSTOMER_NOT_REACHABLE', language: 'hinglish' as Lang, brand: '', fault: '', use_model: false })
  const [turns, setTurns] = useState<string[]>([])
  const [text, setText] = useState('')
  const { data: books } = useQuery({ queryKey: ['playbooks'], queryFn: () => api<{ brands: { name: string }[] }>('/ops/playbooks') })
  const play = useMutation({ mutationFn: (all: string[]) => api<SimTrace>('/ops/lab/simulate', { body: { ...form, brand: form.brand || null, fault: form.fault || null, turns: all } }), onSuccess: (_, all) => { setTurns(all); setText('') } })
  const set = (c: Partial<typeof form>) => { setForm({ ...form, ...c }); setTurns([]); play.reset() }
  const full = turns.length >= 8
  return (
    <div className="grid items-start gap-8 lg:grid-cols-[17rem_minmax(0,1fr)]">
      <div className="space-y-3">
        <label className="block"><span className="text-ink mb-1 block font-medium">Why it failed</span><select className="field" value={form.reason} onChange={(e) => set({ reason: e.target.value })}>{Object.entries(REASON).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label className="block"><span className="text-ink mb-1 block font-medium">Customer's language</span><select className="field" value={form.language} onChange={(e) => set({ language: e.target.value as Lang })}>{Object.entries(LANG).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label className="block"><span className="text-ink mb-1 block font-medium">Playbook</span><select className="field" value={form.brand} onChange={(e) => set({ brand: e.target.value })}><option value="">Starting settings</option>{books?.brands.map((b) => <option key={b.name}>{b.name}</option>)}</select></label>
        <label className="block"><span className="text-ink mb-1 block font-medium">TMS trouble</span><select className="field" value={form.fault} onChange={(e) => set({ fault: e.target.value })}><option value="">None</option><option value="lost_response">Books, but the answer is lost</option><option value="down">Not answering</option></select></label>
        <label className={cx('flex items-start gap-2.5', home.model ? 'cursor-pointer' : 'text-muted')}><input type="checkbox" className="accent-teal mt-0.5 size-4" disabled={!home.model} checked={form.use_model} onChange={(e) => set({ use_model: e.target.checked })} /><span>Ask the language model too<span className="text-muted block text-[0.8125rem]">{home.model ? `${home.model}. Costs a little for each message.` : 'No model is connected.'}</span></span></label>
      </div>
      <div className="border-line bg-paper/60 min-h-80 rounded-md border p-4">
        {play.data ? <TraceView t={play.data} /> : <Empty title="Write as the customer">Try something the agent should find hard. The clock stands at Monday, 14 December, 10:30 am.</Empty>}
        {play.error && <p role="alert" className="text-red mt-3">{play.error.message}</p>}
        <form className="mt-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim()) play.mutate([...turns, text.trim()]) }}>
          <input className="field" aria-label="Customer message" placeholder={full ? 'Eight messages is the limit. Start again.' : 'Customer message'} value={text} maxLength={500} disabled={full} onChange={(e) => setText(e.target.value)} />
          <Button type="submit" variant="primary" busy={play.isPending} disabled={!text.trim() || full}><Send size={14} /> Send</Button>
          {turns.length > 0 && <Button onClick={() => set({})}><RotateCcw size={14} /> Restart</Button>}
        </form>
      </div>
    </div>
  )
}

function Pilot({ home }: { home: LabHome }) {
  const [action, setAction] = useState('')
  const [language, setLanguage] = useState('')
  const [id, setId] = useState(home.pilot[0]?.id ?? '')
  const { data } = useQuery({ queryKey: ['lab-pilot', id], queryFn: () => api<PilotTrace>(`/ops/lab/pilot/${id}`), enabled: !!id, staleTime: Infinity })
  const rows = home.pilot.filter((p) => (!action || p.action === action) && (!language || p.language === language))
  return (
    <>
      <p className="text-muted mb-4 max-w-2xl text-[0.8125rem]">Dellivery's sample conversations, as this release played them offline. Names, addresses and numbers are masked. {num(home.pilot.filter((p) => p.ok).length)} of {num(home.pilot.length)} ended as expected.</p>
      <div className="mb-3 flex flex-wrap gap-2">
        <select aria-label="Expected outcome" className="field w-auto" value={action} onChange={(e) => setAction(e.target.value)}><option value="">All expected outcomes</option>{Object.entries(GOLD).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <select aria-label="Language" className="field w-auto" value={language} onChange={(e) => setLanguage(e.target.value)}><option value="">All languages</option>{Object.entries(LANG).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <span className="text-muted self-center">{num(rows.length)} shown</span>
      </div>
      <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
        <ul className="divide-line border-line max-h-[38rem] divide-y overflow-y-auto border-y" tabIndex={0} aria-label="Pilot conversations">{rows.map((p) => (
          <li key={p.id}><button type="button" aria-current={p.id === id} onClick={() => setId(p.id)} className={cx('hover:bg-paper block w-full px-2 py-2 text-left -outline-offset-2', p.id === id && 'bg-paper-2')}><span className="text-ink block truncate">{p.first || 'The customer never replies'}</span><span className="text-muted text-xs">{p.id} · {LANG[p.language]} · {GOLD[p.action] ?? p.action}{!p.ok && ' · failed'}</span></button></li>
        ))}</ul>
        {data && <div className="border-line bg-paper/60 rounded-md border p-4"><p className="mb-3"><span className="text-muted">Expected: </span><span className="text-ink font-medium">{GOLD[data.action] ?? data.action}</span> <Tag tone={data.ok ? 'teal' : 'red'}>{data.ok ? 'Matched' : 'Did not match'}</Tag></p><TraceView t={data} /></div>}
      </div>
    </>
  )
}

function DrillView() {
  const [id, setId] = useState('')
  const { data, error, isPending, refetch } = useQuery({ queryKey: ['lab-drills'], queryFn: () => api<Drill[]>('/ops/lab/drills'), staleTime: Infinity })
  if (error) return <Failed error={error} retry={refetch} />
  if (isPending) return <Skeleton className="h-96" />
  const d = data.find((x) => x.id === id) ?? data[0]
  const at = d.turns.findIndex((t) => t.decision?.rejected)
  const stopped = d.turns[at]?.decision?.rejected
  const last = d.tms.next_attempt
  return (
    <div className="grid items-start gap-x-10 gap-y-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
      <div className="space-y-6">
        <div><h2 className="text-ink text-base font-semibold">“Your agent moved a parcel to the wrong time.”</h2><p className="text-muted mt-1 max-w-prose">Here a scripted model is wrong on purpose and very sure. Everything after it is the code that runs live. This also runs as a test before each release.</p></div>
        <div role="group" aria-label="Incident" className="divide-line border-line divide-y border-y">{data.map((x) => <button key={x.id} type="button" aria-pressed={x.id === d.id} onClick={() => setId(x.id)} className={cx('hover:bg-paper block w-full px-2 py-2.5 text-left -outline-offset-2', x.id === d.id && 'bg-paper-2')}><span className="text-ink block">{x.title}</span><span className="text-muted text-xs">{LANG[x.language]}. The agent had asked: {x.asked}</span></button>)}</div>
        {stopped && <dl className="divide-line divide-y">
          <Score label="The model said" value={`Yes, ${Math.round(stopped.model_confidence * 100)}% sure`} bad />
          <Score label="Without the check, the TMS would have received" value={upper(stopped.title.replace(/^Not sent to the TMS: |\. Only.*$/g, ''))} bad />
          <Score label="What it received at that point" value="Nothing" />
          <Score label="What the customer got in the end" value={last ? `${day(last.date)}, ${SLOT[last.slot].toLowerCase()}` : 'No booking'} note="After the agent asked again" />
        </dl>}
        <div><h3 className="text-ink font-medium">If a wrong booking ever does get through</h3><ol className="mt-1 list-decimal space-y-1 pl-5"><li>Open the shipment and take over. The agent stops writing to that customer.</li><li>Read Decisions: what the customer wrote, who read it, and what released the change.</li><li>Ask the courier hub to move the booking, then tell the customer. The desk never sends a second booking for the same failed attempt.</li><li>Set the pilot to assisted in Rollout, so a person approves each change until the cause is fixed.</li><li>Add the message to the test cases.</li></ol></div>
      </div>
      <div className="border-line bg-paper/60 rounded-md border p-4"><TraceView key={d.id} t={d} open={at} /></div>
    </div>
  )
}

type Tab = 'results' | 'compare' | 'try' | 'pilot' | 'drill'

export default function Lab() {
  const queries = useQueryClient()
  const toast = useToast()
  const [params, setParams] = useSearchParams()
  const tab = (params.get('tab') as Tab) || 'results'
  const [picked, setPicked] = useState('')
  const [progress, setProgress] = useState<Run | null>(null)
  const { data: home, error, isPending, refetch } = useQuery({ queryKey: ['lab'], queryFn: () => api<LabHome>('/ops/lab') })
  const start = async (use_model: boolean) => {
    try {
      let run = await api<Run>('/ops/lab/runs', { body: { use_model } })
      setProgress(run)
      while (run.status === 'running') { run = await api<Run>(`/ops/lab/runs/${run.id}/step`, { method: 'POST' }); setProgress(run) }
      await queries.invalidateQueries({ queryKey: ['lab'], exact: true })
      if (run.status === 'done') { setPicked(run.id); toast(`${run.summary!.passed} of ${run.summary!.total} cases passed`, run.summary!.passed === run.summary!.total ? 'ok' : 'error') } else toast(run.note ?? 'The run stopped', 'error')
    } catch (e) { toast((e as Error).message, 'error') } finally { setProgress(null) }
  }
  const run = home && (home.runs.find((r) => r.id === picked) ?? release(home))
  return (
    <>
      <PageHead title="Agent Lab" sub="The real agent, in a sealed copy of the world.">
        {progress ? <span role="status" className="flex items-center gap-3"><span className="w-28"><Bar value={progress.done ?? 0} max={progress.total ?? 1} tone="ink" /></span>{progress.done} of {progress.total}</span> : home && (
          <><Button onClick={() => start(false)}><Play size={14} /> Run all cases</Button>{home.model && <Button onClick={() => start(true)}>Run with {home.model.startsWith('gemini') ? 'Gemini' : 'the model'}</Button>}</>
        )}
      </PageHead>
      <p className="border-amber-mark/60 text-ink border-b bg-[repeating-linear-gradient(135deg,var(--color-amber-soft)_0_14px,#fdf6e6_14px_28px)] px-4 py-2 font-medium sm:px-6">Simulation. Nothing on this page reaches the TMS or a customer.</p>
      <div className="border-line border-b px-2 pt-1 sm:px-4"><Tabs<Tab> label="Agent Lab" value={tab} onChange={(t) => setParams(t === 'results' ? {} : { tab: t }, { replace: true })} items={[{ key: 'results', label: 'Results' }, { key: 'compare', label: 'Compare versions' }, { key: 'drill', label: 'Incident drill' }, { key: 'try', label: 'Try a conversation' }, { key: 'pilot', label: 'Pilot conversations' }]} /></div>
      <div className="max-w-6xl px-4 py-6 sm:px-6">
        {error && !home ? <Failed error={error} retry={refetch} /> : isPending || !home ? <Skeleton className="h-96" /> : tab === 'compare' ? <Compare home={home} /> : tab === 'drill' ? <DrillView /> : tab === 'try' ? <Try home={home} /> : tab === 'pilot' ? <Pilot home={home} /> : !run ? <Empty title="No run yet">Run all cases to see how the agent does.</Empty> : (
          <>
            <label className="mb-7 flex max-w-xl items-center gap-3"><span className="text-muted shrink-0">Showing run</span><select className="field" value={run.id} onChange={(e) => setPicked(e.target.value)}>{home.runs.map((r) => <option key={r.id} value={r.id}>{name(r)}</option>)}</select></label>
            <Results key={run.id} home={home} run={run} />
          </>
        )}
      </div>
    </>
  )
}
