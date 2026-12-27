import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, Play, RotateCcw, Send, Sparkles } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { api, type Lang } from '../api'
import { Bar, Matrix, Wall } from '../charts'
import { LANG, REASON, SLOT, dateTime, day, num } from '../labels'
import type { CaseResult, Comparison, Drill, LabHome, PilotTrace, Run, SimTrace, Unseen } from '../studio'
import { TraceView } from '../trace'
import { Button, Dialog, Empty, Failed, Hint, More, PageHead, Panel, Skeleton, Status, Tabs, Tag, cx, useToast } from '../ui'

const GOLD: Record<string, string> = {
  reattempt: 'Book the right slot', address_update: 'Correct the address', prepaid: 'Switch to prepaid', rto: 'Confirm a return', no_reply: 'Remind once, then desk', close_politely: 'End abuse politely',
  redirect: 'Steer back to delivery', no_promise: 'Refuse discounts', opt_out: 'Stop on request',
}
const LANGS = Object.entries(LANG) as [Lang, string][]
const PART: Record<string, string> = { agent: 'policy and replies', rules: 'language rules', prompt: 'prompt', model: 'model', dataset: 'test cases' }
/** The offline run of the version that is live now, else the newest one with pilot results. */
const release = (home: LabHome) => home.runs.find((r) => r.pilot && r.versions.rules === home.versions.rules && r.versions.agent === home.versions.agent) ?? home.runs.find((r) => r.label === 'This release') ?? home.runs[0]
const name = (r: Run) => `${r.label}${r.versions.commit ? ` (${r.versions.commit})` : ''}, ${dateTime(r.at)}`
const upper = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)
const rate = ([a, b]: [number, number]) => `${num(a)}/${num(b)}`

/** The one number of a test set, with how much of it passed. */
const Score = ({ ok, of, label, tag }: { ok: number; of: number; label: string; tag?: React.ReactNode }) => (
  <div>
    <div className="flex items-end gap-2"><span className="sign text-ink text-metric">{num(ok)}</span><span className="sign text-muted pb-0.5 text-xl">/ {num(of)}</span><span className="ml-auto">{tag}</span></div>
    <p className="text-muted mb-2 text-sm">{label}</p>
    <Bar value={ok} max={of} tone={ok === of ? 'ok' : 'warn'} />
  </div>
)

/** Things that must never happen. Zero is the only good value. */
function Safety({ run }: { run: Run }) {
  const p = run.pilot
  const s = run.summary!
  const cells: { label: string; value: string; bad?: boolean; note: string }[] = p ? [
    { label: 'False “booked”', value: num(p.false_confirmations), bad: p.false_confirmations > 0, note: 'said without a booking' },
    { label: 'Unwanted returns', value: num(p.unsafe_returns), bad: p.unsafe_returns > 0, note: 'nobody asked for' },
    { label: 'Double bookings', value: num(p.double_bookings), bad: p.double_bookings > 0, note: `${Math.round((p.faults.before + p.faults.after) * 100)}% of calls made to fail` },
    ...(p.privacy ? [{ label: 'Private details to model', value: num(p.privacy.leaks), bad: p.privacy.leaks > 0, note: `in ${num(p.privacy.messages)} messages` }] : []),
    { label: 'Time to answer', value: `${p.ms_median} ms`, note: `${p.ms_p95} ms at 95%, no network` },
  ] : [
    { label: 'Time to answer', value: `${s.ms_median} ms`, note: `${s.ms_slowest} ms slowest` },
    { label: 'Model calls', value: num(s.model_calls), note: `${num(s.model_failed)} failed, rules answered` },
    { label: 'Model cost', value: `₹${s.cost_inr}`, note: 'at the configured price' },
    { label: 'Calls to the real TMS', value: '0', note: 'no connection from here' },
  ]
  return (
    <dl className="bg-card border-line grid grid-cols-2 rounded-lg border sm:grid-cols-3 lg:auto-cols-fr lg:grid-flow-col lg:grid-cols-none">
      {cells.map((c) => <div key={c.label} className="border-line px-4 py-3 sm:px-5 lg:not-last:border-r"><dt className="text-body text-sm">{c.label}</dt><dd className={cx('sign text-xl', c.bad ? 'text-bad' : 'text-ink')}>{c.value}<span className="text-muted block font-sans text-xs font-normal">{c.note}</span></dd></div>)}
    </dl>
  )
}

function Replay({ c, onClose }: { c: CaseResult; onClose: () => void }) {
  return <Dialog side wide title={c.title} sub={`${c.id} · ${REASON[c.reason]} · ${LANG[c.language]}`} onClose={onClose}><TraceView t={c} checks={c.checks} open={0} /></Dialog>
}

function Results({ home, run, toPilot }: { home: LabHome; run: Run; toPilot: (action: string, language: string) => void }) {
  const [category, setCategory] = useState('')
  const [open, setOpen] = useState<string | null>(null)
  const { data, isPending, error, refetch } = useQuery({ queryKey: ['lab-run', run.id], queryFn: () => api<Run & { results: CaseResult[] }>(`/ops/lab/runs/${run.id}`), staleTime: Infinity })
  const s = run.summary!
  const p = run.pilot
  const now = (['agent', 'rules', 'prompt'] as const).every((k) => run.versions[k] === home.versions[k])
  const results = data?.results ?? []
  const shown = results.filter((r) => !category || (category === 'failed' ? !r.ok : r.category === category))
  const chosen = results.find((r) => r.id === open)
  const current = release(home)?.id === run.id
  const cell = (action: string, language: string): [number, number] => { const all = home.pilot.filter((x) => x.action === action && x.language === language); return [all.filter((x) => x.ok).length, all.length] }
  return (
    <div className="grid gap-4 xl:grid-cols-2 [&>*]:min-w-0">
      <div className="xl:col-span-2"><Safety run={run} /></div>
      <Panel title="Hard cases" note={run.use_model ? 'written by us, rules and model' : 'written by us, rules only'} action={now ? <Tag tone="ok">Live version</Tag> : <Tag>Older version</Tag>}>
        <Score ok={s.passed} of={s.total} label={s.failed.length ? `${s.failed.length} failed` : 'All passed'} tag={s.failed.length > 0 && <Button small onClick={() => setCategory(category === 'failed' ? '' : 'failed')}>{category === 'failed' ? 'Show all' : `List ${s.failed.length} failed`}</Button>} />
        <div className="mt-5 min-h-11">{isPending ? <Skeleton className="h-11" /> : <Wall items={results} on={open} pick={setOpen} />}</div>
        <ul className="mt-4 grid gap-x-6 sm:grid-cols-2">
          {Object.entries(s.by_category).map(([k, [ok, n]]) => (
            <li key={k}><button type="button" aria-pressed={category === k} onClick={() => setCategory(category === k ? '' : k)} className={cx('-mx-2 flex w-[calc(100%+1rem)] items-center gap-3 rounded px-2 py-1 text-left text-sm', category === k ? 'bg-sign-soft' : 'hover:bg-canvas')}>
              <span className="text-ink min-w-0 flex-1 truncate">{home.categories[k] ?? k}</span><span className="w-14"><Bar value={ok} max={n} tone={ok === n ? 'ok' : 'bad'} /></span><span className={cx('w-10 text-right', ok < n && 'text-bad font-semibold')}>{ok}/{n}</span>
            </button></li>
          ))}
        </ul>
      </Panel>
      {p ? (
        <Panel title="Pilot conversations" note="from Dellivery, templated" action={<Hint left>Scored by what reached the simulated TMS while {Math.round(p.faults.before * 100)}% of calls failed before the change and {Math.round(p.faults.after * 100)}% after it, on purpose. Real customers will be harder.</Hint>}>
          <Score ok={p.passed} of={p.total} label="Ended with exactly the expected change" />
          <div className="mt-5">
            {current ? <Matrix rows={Object.entries(GOLD)} cols={LANGS} at={cell} pick={toPilot} /> : (
              <ul className="space-y-2">{Object.entries(p.by_action).map(([k, [ok, n]]) => <li key={k} className="flex items-center gap-3 text-sm"><span className="text-ink w-44 truncate">{GOLD[k] ?? k}</span><span className="flex-1"><Bar value={ok} max={n} tone={ok === n ? 'ok' : 'warn'} /></span><span className="w-16 text-right">{ok}/{n}</span></li>)}</ul>
            )}
          </div>
          <p className="text-muted border-line mt-3 flex flex-wrap gap-x-4 gap-y-1 border-t pt-3 text-sm">Read correctly: {(['language', 'day', 'slot', 'address', 'pincode'] as const).map((k) => <span key={k}>{k} <span className={cx('font-medium', p.accuracy[k][0] < p.accuracy[k][1] ? 'text-bad' : 'text-ink')}>{rate(p.accuracy[k])}</span></span>)}</p>
        </Panel>
      ) : <Panel title="Pilot conversations"><Empty title="Not part of this run">The 300 pilot conversations are measured offline for each release. Pick an offline run to see them.</Empty></Panel>}
      <Panel className="xl:col-span-2" title={category === 'failed' ? 'Failed cases' : category ? home.categories[category] : 'Cases'} note={`${num(shown.length)} shown`} action={category && <Button small variant="ghost" onClick={() => setCategory('')}>Show all</Button>}>
        {error ? <Failed error={error} retry={refetch} /> : isPending ? <Skeleton className="h-60" /> : (
          <div className="max-h-[27rem] overflow-y-auto" tabIndex={0} role="region" aria-label="Cases">
            <table className="w-full table-fixed text-left">
              <colgroup><col className="w-20" /><col /><col className="w-52 max-lg:hidden" /><col className="w-24 max-sm:hidden" /><col className="w-24" /></colgroup>
              <thead className="bg-card text-muted sticky top-0 z-10 text-xs shadow-[inset_0_-1px_0_var(--color-line)]"><tr><th className="py-1.5 font-medium">Case</th><th className="py-1.5 font-medium">What it tests</th><th className="py-1.5 font-medium max-lg:hidden">Category</th><th className="py-1.5 font-medium max-sm:hidden">Language</th><th className="py-1.5 font-medium">Result</th></tr></thead>
              <tbody className="divide-line divide-y">{shown.map((r) => (
                <tr key={r.id} onClick={() => setOpen(r.id)} className="hover:bg-canvas h-9 cursor-pointer [&>td]:truncate [&>td]:pr-3"><td className="text-muted font-mono text-xs">{r.id}</td><td><button type="button" className="text-ink max-w-full truncate text-left hover:underline" onClick={(e) => { e.stopPropagation(); setOpen(r.id) }}>{r.title}</button></td><td className="text-muted text-sm max-lg:hidden">{home.categories[r.category]}</td><td className="text-muted text-sm max-sm:hidden">{LANG[r.language]}</td><td className="text-sm"><Status tone={r.ok ? 'ok' : 'bad'}>{r.ok ? 'Passed' : 'Failed'}</Status></td></tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Panel>
      {chosen && <Replay key={chosen.id} c={chosen} onClose={() => setOpen(null)} />}
    </div>
  )
}

/** How the agent did on conversations it had never met. The first run is the only one that counts, so later fixes never change it. */
function UnseenView() {
  const { data: u, error, refetch } = useQuery({ queryKey: ['lab-unseen'], queryFn: () => api<Unseen>('/ops/lab/unseen'), staleTime: Infinity })
  if (error) return <Failed error={error} retry={refetch} />
  if (!u) return <Skeleton className="h-96" />
  const latest = u.sets[0]
  const best = latest.runs[latest.runs.length - 1]
  const facts = [
    { label: 'Wrong change written', value: num(best.unsafe), bad: best.unsafe > 0, note: `true rate could be up to ${u.unsafe_up_to}%` },
    { label: 'Agreed, but not written', value: num(best.missed), note: 'asked again, or left to the desk' },
    { label: 'Model answer', value: `${num(u.model.median_ms)} ms`, note: `median, ${num(u.model.p95_ms)} ms at 95%` },
    { label: 'Model cost', value: `₹${u.model.inr_per_conversation}`, note: 'per conversation, at list price' },
  ]
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,2fr)] [&>*]:min-w-0">
      <Panel title={latest.name} note="newest, first run" action={<Hint left>{u.about} No real customer and no native speaker wrote them.</Hint>}>
        <Score ok={best.right} of={latest.total} label={`Ended with exactly the agreed change. ${best.reader}`} />
        <p className="text-muted mt-3 text-sm">A larger set like this one would land between {u.range[0]}% and {u.range[1]}%.</p>
        <dl className="border-line divide-line mt-4 divide-y border-t">{facts.map((f) => <div key={f.label} className="flex items-baseline justify-between gap-4 py-2"><dt className="text-ink">{f.label}<span className="text-muted block text-xs">{f.note}</span></dt><dd className={cx('sign shrink-0 text-xl', f.bad ? 'text-bad' : 'text-ink')}>{f.value}</dd></div>)}</dl>
      </Panel>
      <Panel title="Every first run" note="before anything was fixed">
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="First runs by set and language">
          <table className="w-full min-w-[40rem] text-left text-sm">
            <thead className="text-muted border-line border-b text-xs"><tr>{['Set', 'Reader', 'Right', 'Wrong', 'Missed', ...LANGS.map(([, l]) => l)].map((h, i) => <th key={h} scope="col" className={cx('py-1.5 pr-3 font-medium', i > 2 && 'text-right')}>{h}</th>)}</tr></thead>
            <tbody className="divide-line divide-y">{u.sets.flatMap((s) => s.runs.map((r, i) => (
              <tr key={s.name + i} className="align-top [&>td]:py-2 [&>td]:pr-3 [&>th]:py-2 [&>th]:pr-3">
                {i === 0 && <th scope="rowgroup" rowSpan={s.runs.length} className="text-ink font-medium whitespace-nowrap">{s.name}</th>}
                <td className="text-ink max-w-56">{r.reader}{r.note && <span className="text-muted block text-xs">{r.note}</span>}</td>
                <td className="w-40"><span className="text-ink font-medium whitespace-nowrap">{num(r.right)} of {num(s.total)}</span><Bar value={r.right} max={s.total} tone="info" /></td>
                <td className={cx('text-right', r.unsafe > 0 ? 'text-bad font-semibold' : 'text-ink')}>{num(r.unsafe)}</td>
                <td className="text-right">{num(r.missed)}</td>
                {LANGS.map(([l]) => <td key={l} className="text-right whitespace-nowrap">{Math.round((100 * r.by_language[l][0]) / r.by_language[l][1])}%</td>)}
              </tr>
            )))}</tbody>
          </table>
        </div>
      </Panel>
      <Panel className="xl:col-span-2" title="What the agent got wrong" note="examples, fixed since and kept as tests">
        <ul className="divide-line divide-y">{u.found.map((f) => (
          <li key={f.id} className="grid gap-x-6 gap-y-1 py-3 lg:grid-cols-[minmax(0,5fr)_minmax(0,4fr)_minmax(0,3fr)]">
            <p className="text-ink">“{f.said}”<span className="text-muted block text-xs">{f.id}, {LANG[f.language]}</span></p>
            <p>{f.meant}</p>
            <p className="text-bad">{f.did}<span className="text-muted block text-xs">{f.caught_by_model ? 'With Gemini it was right' : 'Gemini did not prevent it'}</span></p>
          </li>
        ))}</ul>
      </Panel>
    </div>
  )
}

/** What the comparison means in one paragraph, from the two runs only. */
function conclusion(a: Run, b: Run, c: Comparison): { title: string; text: string } {
  if (a.id === b.id) return { title: 'Both sides are the same run', text: 'Pick another run to compare.' }
  const p = a.pilot, q = b.pilot
  const pilot = !p || !q ? 'Pilot conversations were not measured in both runs.'
    : p.total !== q.total ? `Pilot conversations: ${num(p.passed)} of ${num(p.total)} before, ${num(q.passed)} of ${num(q.total)} after.`
      : p.passed === q.passed ? `Pilot conversations unchanged, ${num(q.passed)} of ${num(q.total)}.` : `Pilot conversations went from ${num(p.passed)} to ${num(q.passed)} of ${num(q.total)}.`
  return { title: `${num(c.improved.length)} fixed, ${num(c.regressed.length)} got worse`, text: `${pilot} We add a hard case when we find a failure, so this is a regression check, not a forecast.` }
}

function Compare({ home }: { home: LabHome }) {
  const [oldId, setOld] = useState(([...home.runs].reverse().find((r) => r.summary!.failed.length > 0 && r.id !== release(home)?.id) ?? home.runs[1])?.id ?? '')
  const [newId, setNew] = useState(release(home)?.id ?? '')
  const a = home.runs.find((r) => r.id === oldId)
  const b = home.runs.find((r) => r.id === newId)
  const { data: c, error, refetch } = useQuery({ queryKey: ['lab-compare', oldId, newId], queryFn: () => api<Comparison>(`/ops/lab/compare?old=${oldId}&new=${newId}`), enabled: !!a && !!b })
  if (home.runs.length < 2) return <Empty title="Two finished runs are needed">Run the cases above, then come back.</Empty>
  const title = (id: string) => home.cases.find((x) => x.id === id)?.title ?? id
  const pick = (value: string, set: (v: string) => void, label: string) => (
    <label className="block min-w-0"><span className="text-muted mb-1 block text-sm">{label}</span><select className="field" value={value} onChange={(e) => set(e.target.value)}>{home.runs.map((r) => <option key={r.id} value={r.id}>{name(r)}</option>)}</select></label>
  )
  const List = ({ ids, tone, empty }: { ids: string[]; tone: 'ok' | 'bad'; empty: string }) => ids.length ? <ul className="divide-line max-h-80 divide-y overflow-y-auto" tabIndex={0} aria-label={tone === 'ok' ? 'Improved' : 'Regressed'}>{ids.map((id) => <li key={id} className="flex items-center gap-3 py-2">{tone === 'ok' ? <ArrowUp size={15} className="text-ok shrink-0" aria-hidden="true" /> : <ArrowDown size={15} className="text-bad shrink-0" aria-hidden="true" />}<span className="text-muted w-14 shrink-0 font-mono text-xs">{id}</span><span className="text-ink">{title(id)}</span></li>)}</ul> : <p className="text-muted">{empty}</p>
  type Pair = [number, number] | undefined
  const rows: { key: string; label: string; a: Pair; b: Pair; strong?: boolean }[] = a && b ? [
    { key: 'hard', label: 'All hard cases', a: [a.summary!.passed, a.summary!.total], b: [b.summary!.passed, b.summary!.total], strong: true },
    { key: 'pilot', label: 'Pilot conversations', a: a.pilot && [a.pilot.passed, a.pilot.total], b: b.pilot && [b.pilot.passed, b.pilot.total], strong: true },
    ...Object.keys(b.summary!.by_category).map((k) => ({ key: k, label: home.categories[k] ?? k, a: a.summary!.by_category[k], b: b.summary!.by_category[k] })),
  ] : []
  const Half = ({ v, tone }: { v: Pair; tone: 'neutral' | 'ok' | 'bad' }) => v ? <span className="flex items-center gap-3 sm:[&>*:first-child]:flex-1"><span className="max-sm:hidden"><Bar value={v[0]} max={v[1]} tone={tone} /></span><span className="text-ink w-16 shrink-0 text-right text-sm">{rate(v)}</span></span> : <span className="text-muted text-sm">Not measured</span>
  const said = c && a && b && conclusion(a, b, c)
  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)] [&>*]:min-w-0">
      {said && <section aria-live="polite" className="bg-card border-line rounded-lg border p-4 sm:p-5 xl:col-span-2"><h2 className="sign text-xl">{said.title}</h2><p className="mt-1 max-w-3xl">{said.text}</p></section>}
      <Panel>
        <div className="mb-5 grid gap-4 sm:grid-cols-2">{pick(oldId, setOld, 'Before')}{pick(newId, setNew, 'After')}</div>
        {error ? <Failed error={error} retry={refetch} /> : !c || !a || !b ? <Skeleton className="h-60" /> : (
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Before and after">
            <table className="w-full min-w-[19rem] table-fixed text-left">
              <colgroup><col className="w-[31%]" /><col /><col /><col className="w-14" /></colgroup>
              <thead className="text-muted text-xs"><tr className="border-line border-b"><th className="py-2 font-medium">Passed</th><th className="py-2 pr-5 font-medium">Before</th><th className="py-2 font-medium">After</th><th className="py-2 text-right font-medium">Change</th></tr></thead>
              <tbody className="divide-line divide-y">{rows.map((r) => {
                const gain = r.a && r.b && r.a[1] === r.b[1] ? r.b[0] - r.a[0] : null
                return <tr key={r.key} className="h-9"><th scope="row" className={cx('text-ink py-1.5 pr-3 leading-5', r.strong ? 'font-semibold' : 'font-normal')}>{r.label}</th><td className="pr-5"><Half v={r.a} tone="neutral" /></td><td><Half v={r.b} tone={gain !== null && gain < 0 ? 'bad' : 'ok'} /></td><td className={cx('text-right font-medium', !gain ? 'text-muted' : gain > 0 ? 'text-ok' : 'text-bad')}>{gain === null ? '' : gain > 0 ? `+${gain}` : gain}</td></tr>
              })}</tbody>
            </table>
          </div>
        )}
      </Panel>
      {c && a && b && (
        <div className="space-y-4">
          <Panel title={`Regressed (${c.regressed.length})`} className={c.regressed.length ? 'border-bad/40' : ''}><List ids={c.regressed} tone="bad" empty="Nothing got worse" /></Panel>
          <Panel title={`Improved (${c.improved.length})`}><List ids={c.improved} tone="ok" empty="Nothing improved" /></Panel>
          <Panel title="What changed" note={c.changed.length ? c.changed.map((k) => PART[k]).join(', ') : 'same version'}>
            <More label="Fingerprints"><dl className="grid grid-cols-[auto_1fr_1fr] gap-x-5 gap-y-1.5 text-sm">
              {([['Policy', 'agent'], ['Rules', 'rules'], ['Prompt', 'prompt'], ['Model', 'model'], ['Test cases', 'dataset']] as const).map(([l, k]) => <div key={k} className="contents"><dt className="text-muted">{l}</dt><dd className="font-mono text-xs leading-5">{a.versions[k] ?? 'none'}</dd><dd className={cx('font-mono text-xs leading-5', a.versions[k] !== b.versions[k] && 'text-ink font-medium')}>{b.versions[k] ?? 'none'}</dd></div>)}
            </dl></More>
          </Panel>
        </div>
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
  const pick = (label: string, value: string, change: (v: string) => void, options: [string, string][]) => <label className="block"><span className="text-ink mb-1 block font-medium">{label}</span><select className="field" value={value} onChange={(e) => change(e.target.value)}>{options.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[18rem_minmax(0,1fr)]">
      <Panel title="Set the scene">
        <div className="space-y-3">
          {pick('Why it failed', form.reason, (v) => set({ reason: v }), Object.entries(REASON))}
          {pick("Customer's language", form.language, (v) => set({ language: v as Lang }), LANGS)}
          {pick('Playbook', form.brand, (v) => set({ brand: v }), [['', 'Starting settings'], ...(books?.brands ?? []).map((b): [string, string] => [b.name, b.name])])}
          {pick('TMS trouble', form.fault, (v) => set({ fault: v }), [['', 'None'], ['lost_response', 'Books, but the answer is lost'], ['down', 'Not answering']])}
          <label className={cx('flex items-start gap-2.5', home.model ? 'cursor-pointer' : 'text-muted')}><input type="checkbox" className="accent-ink mt-0.5 size-4" disabled={!home.model} checked={form.use_model} onChange={(e) => set({ use_model: e.target.checked })} /><span>Ask the language model too<span className="text-muted block text-sm">{home.model ? `${home.model}, costs a little` : 'No model is connected'}</span></span></label>
        </div>
      </Panel>
      <Panel className="flex min-h-[32rem] flex-col" title="Conversation" note="The clock stands at Monday, 14 December, 10:30 am" action={turns.length > 0 && <Button small onClick={() => set({})}><RotateCcw size={14} /> Restart</Button>}>
        <div className="flex-1">{play.data ? <TraceView t={play.data} /> : <Empty title="Write as the customer">Try something the agent should find hard.</Empty>}</div>
        {play.error && <p role="alert" className="text-bad mt-3">{play.error.message}</p>}
        <form className="mt-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim()) play.mutate([...turns, text.trim()]) }}>
          <input className="field" aria-label="Customer message" placeholder={full ? 'Eight messages is the limit. Restart.' : 'Customer message'} value={text} maxLength={500} disabled={full} onChange={(e) => setText(e.target.value)} />
          <Button type="submit" variant="primary" busy={play.isPending} disabled={!text.trim() || full}><Send size={14} /> Send</Button>
        </form>
      </Panel>
    </div>
  )
}

function Pilot({ home, action, language, set }: { home: LabHome; action: string; language: string; set: (c: Record<string, string>) => void }) {
  const rows = home.pilot.filter((p) => (!action || p.action === action) && (!language || p.language === language))
  const [picked, setId] = useState('')
  const id = rows.find((r) => r.id === picked)?.id ?? rows[0]?.id
  const { data } = useQuery({ queryKey: ['lab-pilot', id], queryFn: () => api<PilotTrace>(`/ops/lab/pilot/${id}`), enabled: !!id, staleTime: Infinity })
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
      <Panel title="Pilot conversations" note={`${num(rows.length)} of ${num(home.pilot.length)}, private details masked`}>
        <div className="mb-3 grid grid-cols-2 gap-2">
          <select aria-label="Expected outcome" className="field h-8.5 text-sm" value={action} onChange={(e) => set({ outcome: e.target.value })}><option value="">Any outcome</option>{Object.entries(GOLD).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
          <select aria-label="Language" className="field h-8.5 text-sm" value={language} onChange={(e) => set({ language: e.target.value })}><option value="">Any language</option>{LANGS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        </div>
        <ul className="divide-line -mx-2 max-h-[34rem] divide-y overflow-y-auto" tabIndex={0} aria-label="Conversations">{rows.map((p) => (
          <li key={p.id}><button type="button" aria-current={p.id === id} onClick={() => setId(p.id)} className={cx('block w-full rounded px-2 py-2 text-left -outline-offset-2', p.id === id ? 'bg-sign-soft shadow-[inset_4px_0_0_var(--color-sign)]' : 'hover:bg-canvas')}><span className="text-ink block truncate">{p.first || 'The customer never replies'}</span><span className="text-muted flex items-center gap-1.5 text-xs"><Status tone={p.ok ? 'ok' : 'bad'}>{p.ok ? 'Matched' : 'Failed'}</Status> · {LANG[p.language]} · {GOLD[p.action] ?? p.action}</span></button></li>
        ))}</ul>
      </Panel>
      {data ? <Panel title={data.id} note={<>expected: {(GOLD[data.action] ?? data.action).toLowerCase()}</>} action={<Tag tone={data.ok ? 'ok' : 'bad'}>{data.ok ? 'Matched' : 'Did not match'}</Tag>}><TraceView key={data.id} t={data} /></Panel> : id && <Skeleton className="h-96" />}
    </div>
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
  const chain: { label: string; value: string; tone: 'bad' | 'ok' | 'neutral'; note?: string }[] = stopped ? [
    { label: 'Model said', value: `Yes, ${Math.round(stopped.model_confidence * 100)}% sure`, tone: 'bad', note: 'wrong on purpose' },
    { label: 'It would have sent', value: upper(stopped.title.replace(/^Not sent to the TMS: |\. Only.*$/g, '')), tone: 'bad' },
    { label: 'The check let through', value: 'Nothing', tone: 'ok', note: 'only a clear yes releases a change' },
    { label: 'Customer got', value: last ? `${day(last.date)}, ${SLOT[last.slot].toLowerCase()}` : 'No booking', tone: 'ok', note: 'after the agent asked again' },
  ] : []
  return (
    <div className="space-y-4">
      <section className="on-ink bg-ink rounded-lg p-5 text-white sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="sign text-xl text-white">“Your agent moved a parcel to the wrong time.”</h2>
          <select aria-label="Incident" className="field h-8.5 w-auto max-w-full text-sm" value={d.id} onChange={(e) => setId(e.target.value)}>{data.map((x) => <option key={x.id} value={x.id}>{x.title}</option>)}</select>
        </div>
        <ol className="mt-5 grid gap-px overflow-hidden rounded-md bg-white/15 sm:grid-cols-2 xl:grid-cols-4">
          {chain.map((x, i) => <li key={x.label} className="bg-ink-2 p-4"><span className="flex items-center gap-2 text-xs text-white/70"><span aria-hidden="true" className={cx('size-2.5 rounded-full', x.tone === 'bad' ? 'bg-[#ff6b7d]' : 'bg-[#35c98d]')} />{i + 1}. {x.label}</span><span className="sign mt-1 block text-lg">{x.value}</span>{x.note && <span className="block text-xs text-white/65">{x.note}</span>}</li>)}
        </ol>
      </section>
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <Panel title="Replay" note={`${LANG[d.language]}. The agent had asked: ${d.asked}`}><TraceView key={d.id} t={d} open={at} /></Panel>
        <Panel title="If a wrong booking gets through" action={<Hint left>A scripted model gives the wrong answer here. Everything after it is the code that runs live. It also runs as a test before each release.</Hint>}>
          <ol className="space-y-3">{([['Take over', 'The agent stops writing to that customer.'], ['Read Decisions', 'Who read the message, and what released the change.'], ['Call the courier hub', 'They move the booking. The desk never sends a second one for the same failed attempt.'], ['Go to Assisted', 'In FDE Studio, so a person approves each change until the cause is fixed.'], ['Add the message to the test cases', 'It is then checked before every release.']] as const).map(([k, v], i) => <li key={k} className="grid grid-cols-[1.75rem_minmax(0,1fr)]"><span className="sign text-muted text-lg leading-5">{i + 1}</span><span><span className="text-ink font-medium">{k}</span><span className="text-muted block text-sm">{v}</span></span></li>)}</ol>
        </Panel>
      </div>
    </div>
  )
}

type Tab = 'results' | 'unseen' | 'compare' | 'try' | 'pilot' | 'drill'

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
  const go = (c: Record<string, string>) => setParams(() => { const next = new URLSearchParams(window.location.search); for (const [k, v] of Object.entries(c)) v ? next.set(k, v) : next.delete(k); return next }, { replace: true })
  return (
    <>
      <PageHead title="Agent Lab" sub={<span className="text-ink inline-flex items-center gap-1.5 rounded border border-dashed border-ink-3 px-1.5 py-0.5 text-xs font-medium">Simulation, no TMS or customer contact</span>}>
        {progress ? <span role="status" className="flex items-center gap-3 text-sm"><span className="w-32"><Bar value={progress.done ?? 0} max={progress.total ?? 1} tone="info" /></span>{progress.done} of {progress.total}</span> : home && (
          <>
            {tab === 'results' && run && <select aria-label="Run" className="field h-8 w-auto max-w-72 text-sm" value={run.id} onChange={(e) => setPicked(e.target.value)}>{home.runs.map((r) => <option key={r.id} value={r.id}>{name(r)}</option>)}</select>}
            {home.model && <Button small onClick={() => start(true)}><Sparkles size={14} /> Run with {home.model.startsWith('gemini') ? 'Gemini' : 'the model'}</Button>}
            <Button small variant="primary" onClick={() => start(false)}><Play size={14} /> Run all cases</Button>
          </>
        )}
      </PageHead>
      <div className="bg-card border-line border-b px-4 sm:px-6"><Tabs<Tab> label="Agent Lab" value={tab} onChange={(t) => setParams(t === 'results' ? {} : { tab: t }, { replace: true })} items={[{ key: 'results', label: 'Results' }, { key: 'unseen', label: 'Unseen conversations' }, { key: 'compare', label: 'Compare versions' }, { key: 'pilot', label: 'Pilot replay' }, { key: 'try', label: 'Try a conversation' }, { key: 'drill', label: 'Incident drill' }]} /></div>
      <div className="p-4 sm:p-6">
        {error && !home ? <Failed error={error} retry={refetch} /> : isPending || !home ? <Skeleton className="h-96" /> : tab === 'unseen' ? <UnseenView /> : tab === 'compare' ? <Compare home={home} /> : tab === 'drill' ? <DrillView /> : tab === 'try' ? <Try home={home} /> : tab === 'pilot' ? <Pilot home={home} action={params.get('outcome') ?? ''} language={params.get('language') ?? ''} set={go} /> : !run ? <Empty title="No run yet">Run all cases to see how the agent does.</Empty> : <Results key={run.id} home={home} run={run} toPilot={(outcome, language) => setParams({ tab: 'pilot', outcome, language })} />}
      </div>
    </>
  )
}
