import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Lock, TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { api, type Lang } from '../api'
import { HTML_LANG, LANG, REASON, dateTime, num } from '../labels'
import { MODE, WRITE, type Change, type DraftCheck, type Mode, type Playbook, type PlaybookConfig } from '../studio'
import { Button, Dialog, Empty, Failed, PageHead, Section, Skeleton, Tag, cx, useToast } from '../ui'

const ACTIONS: { key: keyof PlaybookConfig['actions']; label: string; off: string }[] = [
  { key: 'reattempt', label: 'Book a new delivery slot', off: 'Slot requests go to the desk' },
  { key: 'address', label: 'Correct the address', off: 'Address changes go to the desk' },
  { key: 'prepaid', label: 'Switch cash orders to prepaid', off: 'The agent offers cash delivery only' },
  { key: 'rto', label: 'Confirm returns', off: 'Returns go to the desk' },
]
const wait = (m: number) => (m < 60 ? `${m} minutes` : m === 60 ? '1 hour' : `${m / 60} hours`)

function shown(field: string, v: unknown): string {
  if (field === 'languages') return (v as Lang[]).map((l) => LANG[l]).join(', ')
  if (field === 'actions') { const on = ACTIONS.filter((a) => (v as Record<string, boolean>)[a.key]); return on.length ? on.map((a) => a.label.toLowerCase()).join(', ') : 'none' }
  if (field === 'desk_reasons') return (v as string[]).map((r) => REASON[r]).join(', ') || 'none'
  if (field === 'reminder_minutes') return wait(v as number)
  if (field === 'mode') return MODE[v as Mode].label
  if (field === 'disputes') return v === 'desk' ? 'go to the desk at once' : 'agent goes on rebooking'
  if (field === 'tone') return v === 'warm' ? 'by first name' : 'neutral'
  return String(v)
}
const Changes = ({ items }: { items: Change[] }) => <ul className="space-y-0.5">{items.map((c) => <li key={c.field}><span className="text-ink font-medium">{c.label}:</span> <span className="text-muted">{shown(c.field, c.from)}</span> → <span className="text-ink">{shown(c.field, c.to)}</span></li>)}</ul>

function Preview({ check }: { check: DraftCheck }) {
  const [all, setAll] = useState(false)
  const rows = check.preview.filter((p) => all || p.changed)
  const Side = ({ p, lang }: { p: DraftCheck['preview'][0]['after']; lang: Lang }) => (
    <div className="space-y-1.5">
      <p lang={HTML_LANG[lang]} className="text-ink line-clamp-4 whitespace-pre-line">{p.replies.at(-1)?.join('\n') || 'No reply'}</p>
      <p className="text-muted text-[0.8125rem]">{p.writes.length ? `TMS: ${[...new Set(p.writes)].map((w) => WRITE[w] ?? w).join(', ').toLowerCase()}` : 'Nothing sent to the TMS'}{p.desk && `. Desk: ${p.desk}`}</p>
    </div>
  )
  return (
    <Section title="What customers would notice" note="Six fixed conversations, played in the simulator under the published rules and under your draft." action={<Button className="h-8" onClick={() => setAll(!all)}>{all ? 'Only differences' : 'Show all six'}</Button>}>
      {!rows.length && <p className="text-muted">None of the six conversations ends differently.</p>}
      <ul className="divide-line divide-y">{rows.map((p) => (
        <li key={p.title} className="py-3">
          <p className="text-ink font-medium">{p.title} {!p.changed && <Tag>Same</Tag>}</p>
          <p className="text-muted mb-2 text-[0.8125rem]">Customer, {LANG[p.language]}: <span lang={HTML_LANG[p.language]}>{p.turns.map((t) => `“${t}”`).join(' ')}</span></p>
          {p.changed && p.before.opening.join() !== p.after.opening.join() && <p className="mb-2 text-[0.8125rem]">The first message changes to: <span lang={HTML_LANG[p.language]} className="text-ink">“{p.after.opening[0]?.split('\n')[0]}”</span></p>}
          <div className="grid gap-4 md:grid-cols-2"><div><p className="text-muted mb-1 text-xs">Published</p><Side p={p.before} lang={p.language} /></div><div className="md:border-line md:border-l md:pl-4"><p className="text-muted mb-1 text-xs">Draft</p><Side p={p.after} lang={p.language} /></div></div>
        </li>
      ))}</ul>
    </Section>
  )
}

function Import({ onClose, onUse }: { onClose: () => void; onUse: (c: Record<string, unknown>) => void }) {
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  return (
    <Dialog title="Load a configuration" onClose={onClose}>
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); try { const c = JSON.parse(text); if (!c || typeof c !== 'object' || Array.isArray(c)) throw new Error(); onUse(c) } catch { setError('This is not a JSON object.') } }}>
        <p>Paste JSON, for example copied from another brand. It becomes a draft and is checked before anything is published.</p>
        <textarea aria-label="Configuration as JSON" required rows={9} className="field h-auto py-2 font-mono text-xs" value={text} onChange={(e) => setText(e.target.value)} />
        {error && <p role="alert" className="text-red">{error}</p>}
        <Button type="submit" variant="primary" className="w-full">Check it</Button>
      </form>
    </Dialog>
  )
}

function Editor({ book, fixed }: { book: Playbook; fixed: { key: string; text: string }[] }) {
  const [draft, setDraft] = useState<PlaybookConfig>(book.config)
  const [note, setNote] = useState('')
  const [importing, setImporting] = useState(false)
  const queries = useQueryClient()
  const toast = useToast()
  const url = `/ops/playbooks/${encodeURIComponent(book.name)}`
  const check = useMutation({ mutationFn: (config: object) => api<DraftCheck & { config?: PlaybookConfig }>(`${url}/check`, { body: { config } }) })
  const done = (b: Playbook) => { queries.setQueryData(['playbook', b.name], b); queries.invalidateQueries({ queryKey: ['playbooks'] }); queries.invalidateQueries({ queryKey: ['studio'] }) }
  const publish = useMutation({ mutationFn: () => api<Playbook>(`${url}/publish`, { body: { config: draft, note: note.trim(), base: book.version } }), onSuccess: (b) => { toast(`${b.name} now runs version ${b.version}`); done(b) }, onError: (e) => toast(e.message, 'error') })
  const back = useMutation({ mutationFn: (version: number) => api<Playbook>(`${url}/rollback`, { body: { version, base: book.version } }), onSuccess: (b) => { toast(`Rolled back. This is version ${b.version}`); done(b) }, onError: (e) => toast(e.message, 'error') })
  const set = (c: Partial<PlaybookConfig>) => { setDraft({ ...draft, ...c }); check.reset() }
  const dirty = JSON.stringify(draft) !== JSON.stringify(book.config)
  const flip = <T,>(list: T[], x: T) => (list.includes(x) ? list.filter((y) => y !== x) : [...list, x])
  const box = 'accent-teal mt-0.5 size-4'
  return (
    <div className="space-y-10">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div><h2 className="text-ink text-[0.9375rem] font-semibold">{book.name}</h2><p className="text-muted text-[0.8125rem]">Version {book.version}{book.published_at ? `, published by ${book.published_by}, ${dateTime(book.published_at)}` : ', the starting settings'}. {num(book.shipments)} shipments.</p></div>
        <div className="flex gap-2"><Button onClick={() => navigator.clipboard.writeText(JSON.stringify(draft, null, 2)).then(() => toast('Configuration copied'), () => toast('The browser did not allow copying', 'error'))}>Copy as JSON</Button><Button onClick={() => setImporting(true)}>Load JSON</Button></div>
      </div>
      {importing && <Import onClose={() => setImporting(false)} onUse={(c) => { setImporting(false); check.mutate(c, { onSuccess: (r) => { if (r.config) setDraft(r.config) } }) }} />}
      <form className="grid gap-x-12 gap-y-7 lg:grid-cols-2" onSubmit={(e) => { e.preventDefault(); check.mutate(draft) }}>
        <fieldset className="lg:col-span-2"><legend className="text-ink mb-2 font-medium">How far the agent may go for this brand</legend>
          <div className="grid gap-2 sm:grid-cols-3">{(Object.keys(MODE) as Mode[]).map((m) => (
            <label key={m} className={cx('flex cursor-pointer items-start gap-2.5 rounded-md border p-3', draft.mode === m ? 'border-ink bg-paper' : 'border-line hover:border-line-2')}><input type="radio" name="mode" className={box} checked={draft.mode === m} onChange={() => set({ mode: m })} /><span><span className="text-ink block font-medium">{MODE[m].label}</span><span className="text-muted text-[0.8125rem]">{MODE[m].text}</span></span></label>
          ))}</div>
        </fieldset>
        <fieldset><legend className="text-ink mb-2 font-medium">What the agent may do</legend>
          <div className="space-y-2.5">{ACTIONS.map((a) => <label key={a.key} className="flex cursor-pointer items-start gap-2.5"><input type="checkbox" className={box} checked={draft.actions[a.key]} onChange={(e) => set({ actions: { ...draft.actions, [a.key]: e.target.checked } })} /><span className="text-ink">{a.label}{!draft.actions[a.key] && <span className="text-muted block text-[0.8125rem]">{a.off}</span>}</span></label>)}</div>
        </fieldset>
        <fieldset><legend className="text-ink mb-2 font-medium">Failures the desk answers itself</legend>
          <div className="space-y-2.5">{Object.entries(REASON).map(([k, v]) => <label key={k} className="flex cursor-pointer items-start gap-2.5"><input type="checkbox" className={box} checked={draft.desk_reasons.includes(k)} onChange={() => set({ desk_reasons: flip(draft.desk_reasons, k) })} /><span className="text-ink">{v}</span></label>)}</div>
          <p className="text-muted mt-2 text-[0.8125rem]">The agent sends the first message, then a person has the conversation.</p>
        </fieldset>
        <fieldset><legend className="text-ink mb-2 font-medium">Languages</legend>
          <div className="flex flex-wrap gap-x-5 gap-y-2">{(Object.keys(LANG) as Lang[]).map((l) => <label key={l} className="flex cursor-pointer items-center gap-2"><input type="checkbox" className="accent-teal size-4" checked={draft.languages.includes(l)} onChange={() => set({ languages: flip(draft.languages, l) })} />{LANG[l]}</label>)}</div>
        </fieldset>
        <fieldset><legend className="text-ink mb-2 font-medium">Greeting</legend>
          <div className="flex flex-wrap gap-x-5 gap-y-2">{([['formal', 'Neutral: “Hello, …”'], ['warm', 'By first name: “Hello Asha, …”']] as const).map(([k, l]) => <label key={k} className="flex cursor-pointer items-center gap-2"><input type="radio" name="tone" className="accent-teal size-4" checked={draft.tone === k} onChange={() => set({ tone: k })} />{l}</label>)}</div>
        </fieldset>
        <fieldset><legend className="text-ink mb-2 font-medium">When a customer disputes the attempt</legend>
          <div className="space-y-2">{([['continue', 'Go on rebooking while the desk checks'], ['desk', 'Hand over to the desk at once']] as const).map(([k, l]) => <label key={k} className="flex cursor-pointer items-center gap-2"><input type="radio" name="disputes" className="accent-teal size-4" checked={draft.disputes === k} onChange={() => set({ disputes: k })} />{l}</label>)}</div>
        </fieldset>
        <div className="grid grid-cols-2 gap-4">
          <label className="block"><span className="text-ink mb-1 block font-medium">Reminder after</span><select className="field" value={draft.reminder_minutes} onChange={(e) => set({ reminder_minutes: Number(e.target.value) })}>{[...new Set([30, 60, 120, 240, 480, 1440, draft.reminder_minutes])].sort((x, y) => x - y).map((m) => <option key={m} value={m}>{wait(m)}</option>)}</select></label>
          <label className="block"><span className="text-ink mb-1 block font-medium">Desk after unclear messages</span><select className="field" value={draft.unclear_limit} onChange={(e) => set({ unclear_limit: Number(e.target.value) })}>{[1, 2, 3].map((n) => <option key={n}>{n}</option>)}</select></label>
        </div>
        <div className="border-line border-t pt-5 lg:col-span-2">
          <p className="text-ink mb-2 flex items-center gap-2 font-medium"><Lock size={14} aria-hidden="true" /> Fixed for every brand</p>
          <ul className="text-muted grid gap-x-10 gap-y-1 text-[0.8125rem] lg:grid-cols-2">{fixed.map((f) => <li key={f.key}>{f.text}.</li>)}</ul>
        </div>
        <div className="flex gap-2 lg:col-span-2"><Button type="submit" variant="primary" disabled={!dirty} busy={check.isPending}>Check and preview</Button>{dirty && <Button variant="ghost" onClick={() => { setDraft(book.config); check.reset() }}>Undo changes</Button>}</div>
      </form>
      {check.error && <Failed error={check.error} retry={() => check.mutate(draft)} />}
      {check.data && (check.data.problems.length > 0 ? (
        <div role="alert" className="border-red/30 bg-red-soft rounded-md border px-4 py-3"><p className="text-red font-medium">This configuration cannot be published</p><ul className="text-ink mt-1 list-disc pl-5">{check.data.problems.map((p) => <li key={p.field + p.problem}>{p.problem}</li>)}</ul></div>
      ) : (
        <div className="border-line space-y-6 border-t pt-6">
          {check.data.warnings.map((w) => <p key={w} className="text-amber flex items-start gap-2"><TriangleAlert size={16} className="mt-0.5 shrink-0" /> {w}</p>)}
          <Section title="Changes">{check.data.changes.length ? <Changes items={check.data.changes} /> : <p className="text-muted">Same as the published version.</p>}</Section>
          <Preview check={check.data} />
          {check.data.changes.length > 0 && (
            <form className="flex max-w-xl flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); publish.mutate() }}>
              <label className="min-w-60 flex-1"><span className="text-ink mb-1 block font-medium">Why this change</span><input className="field" required minLength={3} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} /></label>
              <Button type="submit" variant="primary" busy={publish.isPending}>Publish version {book.version + 1}</Button>
              {check.data.changes.some((c) => c.field === 'mode') && <p className="text-muted w-full text-[0.8125rem]">Giving the agent more freedom runs the pre-deployment checks first.</p>}
            </form>
          )}
        </div>
      ))}
      <Section title="Versions" note="A version is never edited. Rolling back publishes the old settings as a new version.">
        {!book.versions.length ? <p className="text-muted">Only the starting settings so far.</p> : (
          <ol className="divide-line border-line divide-y border-y">{book.versions.map((v) => (
            <li key={v.version} className="grid gap-x-4 gap-y-1 py-3 sm:grid-cols-[5rem_minmax(0,1fr)_auto]">
              <span className="text-ink font-medium">Version {v.version}</span>
              <div><p className="text-ink">{v.note}</p>{v.changes.length > 0 && <div className="text-[0.8125rem]"><Changes items={v.changes} /></div>}{v.at && <p className="text-muted text-xs">{v.by}, {dateTime(v.at)}</p>}</div>
              {v.version === book.version ? <span><Tag tone="teal">Running</Tag></span> : <Button className="h-8" busy={back.isPending && back.variables === v.version} onClick={() => back.mutate(v.version)}>Roll back to this</Button>}
            </li>
          ))}</ol>
        )}
      </Section>
    </div>
  )
}

export default function Playbooks() {
  const [params, setParams] = useSearchParams()
  const { data, error, isPending, refetch } = useQuery({ queryKey: ['playbooks'], queryFn: () => api<{ brands: { name: string; version: number; mode: Mode; shipments: number }[]; fixed: { key: string; text: string }[]; pilot_mode: Mode }>('/ops/playbooks') })
  const name = data?.brands.find((b) => b.name === params.get('brand'))?.name ?? data?.brands[0]?.name
  const { data: book, error: failed, refetch: again } = useQuery({ queryKey: ['playbook', name], queryFn: () => api<Playbook>(`/ops/playbooks/${encodeURIComponent(name!)}`), enabled: !!name })
  return (
    <>
      <PageHead title="Playbooks" sub="What the agent may do for each brand. A new brand needs settings, not code." />
      <div className="max-w-6xl px-4 py-6 sm:px-6">
        {error && !data ? <Failed error={error} retry={refetch} /> : isPending ? <Skeleton className="h-96" /> : !name ? <Empty title="Brands appear with their first shipment" /> : (
          <div className="grid items-start gap-8 lg:grid-cols-[13rem_minmax(0,1fr)] [&>*]:min-w-0">
            <nav aria-label="Brands"><ul className="flex gap-1 overflow-x-auto lg:flex-col">{data.brands.map((b) => (
              <li key={b.name}><button type="button" aria-current={b.name === name} onClick={() => setParams({ brand: b.name }, { replace: true })} className={cx('w-full rounded-md px-3 py-1.5 text-left whitespace-nowrap', b.name === name ? 'bg-paper-2 text-ink font-medium' : 'hover:bg-paper')}>{b.name}<span className="text-muted block text-xs font-normal">v{b.version}, {MODE[b.mode].label.toLowerCase()}</span></button></li>
            ))}</ul></nav>
            {failed ? <Failed error={failed} retry={again} /> : !book || book.name !== name ? <Skeleton className="h-96" /> : <Editor key={`${book.name}-${book.version}`} book={book} fixed={data.fixed} />}
          </div>
        )}
      </div>
    </>
  )
}
