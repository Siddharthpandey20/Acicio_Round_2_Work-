import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BadgeCheck, ChevronRight, Copy, FileInput, History, Lock, MessagesSquare, PackageX, ShieldCheck, Truck, TriangleAlert, type LucideIcon } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { api, type Lang } from '../api'
import { HTML_LANG, LANG, REASON, dateTime, num } from '../labels'
import { MODE, WRITE, type Change, type DraftCheck, type Mode, type Playbook, type PlaybookConfig } from '../studio'
import { Bar } from '../charts'
import { Button, Dialog, Empty, Failed, PageHead, Panel, Segmented, Skeleton, Tag, cx, useToast } from '../ui'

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
  const differ = check.preview.filter((p) => p.changed).length
  const [all, setAll] = useState<'some' | 'all'>(differ ? 'some' : 'all')
  const rows = check.preview.filter((p) => all === 'all' || p.changed)
  const Side = ({ p, lang, label }: { p: DraftCheck['preview'][0]['after']; lang: Lang; label: string }) => (
    <div className="bg-canvas rounded-md p-3">
      <p className="text-muted mb-1 text-xs font-medium">{label}</p>
      <p lang={HTML_LANG[lang]} className="text-ink line-clamp-4 text-sm whitespace-pre-line">{p.replies.at(-1)?.join('\n') || 'No reply'}</p>
      <p className="text-muted mt-2 text-xs">{p.writes.length ? `TMS: ${[...new Set(p.writes)].map((w) => WRITE[w] ?? w).join(', ').toLowerCase()}` : 'Nothing to the TMS'}{p.desk && ` · Desk: ${p.desk}`}</p>
    </div>
  )
  return (
    <section>
      <div className="mb-2 flex items-center justify-between gap-3"><h3 className="sign text-lg">What customers would notice</h3><Segmented label="Conversations" value={all} onChange={setAll} items={[{ key: 'some', label: `Different (${differ})` }, { key: 'all', label: `All ${check.preview.length}` }]} /></div>
      {!rows.length && <p className="text-muted py-3">None of the {check.preview.length} test conversations ends differently.</p>}
      <ul className="divide-line divide-y">{rows.map((p) => (
        <li key={p.title} className="py-3">
          <p className="text-ink font-medium">{p.title} {!p.changed && <Tag>Same</Tag>}</p>
          <p className="text-muted mb-2 text-sm">{LANG[p.language]}: <span lang={HTML_LANG[p.language]}>{p.turns.map((t) => `“${t}”`).join(' ')}</span></p>
          {p.changed && p.before.opening.join() !== p.after.opening.join() && <p className="mb-2 text-sm">First message becomes <span lang={HTML_LANG[p.language]} className="text-ink">“{p.after.opening[0]?.split('\n')[0]}”</span></p>}
          <div className="grid gap-2 sm:grid-cols-2"><Side p={p.before} lang={p.language} label="Published" /><Side p={p.after} lang={p.language} label="Draft" /></div>
        </li>
      ))}</ul>
    </section>
  )
}

function Import({ onClose, onUse }: { onClose: () => void; onUse: (c: Record<string, unknown>) => void }) {
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  return (
    <Dialog title="Load a configuration" onClose={onClose}>
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); try { const c = JSON.parse(text); if (!c || typeof c !== 'object' || Array.isArray(c)) throw new Error(); onUse(c) } catch { setError('This is not a JSON object.') } }}>
        <p>Paste JSON, for example from another brand. It becomes a draft and is checked first.</p>
        <textarea aria-label="Configuration as JSON" required rows={9} className="field h-auto py-2 font-mono text-xs" value={text} onChange={(e) => setText(e.target.value)} />
        {error && <p role="alert" className="text-bad">{error}</p>}
        <Button type="submit" variant="primary" className="w-full">Check it</Button>
      </form>
    </Dialog>
  )
}

type Stage = 'trigger' | 'conversation' | 'validation' | 'approval' | 'action'
const FIELDS: Record<Stage, (keyof PlaybookConfig)[]> = { trigger: ['desk_reasons'], conversation: ['languages', 'tone', 'reminder_minutes'], validation: ['unclear_limit', 'disputes'], approval: ['mode'], action: ['actions'] }

const Toggle = ({ on, change, label, note, type = 'checkbox', name }: { on: boolean; change: () => void; label: ReactNode; note?: ReactNode; type?: 'checkbox' | 'radio'; name?: string }) => (
  <label className={cx('flex cursor-pointer items-start gap-3 rounded-md border px-3 py-2.5 transition-colors', on ? 'border-ink-3 bg-card' : 'border-line bg-canvas hover:border-line-2')}>
    <input type={type} name={name} className="accent-ink mt-0.5 size-4 shrink-0" checked={on} onChange={change} /><span><span className="text-ink font-medium">{label}</span>{note && <span className="text-muted block text-sm">{note}</span>}</span>
  </label>
)

/** Unpublished drafts by brand. They last until they are published or undone, or the page is reloaded. */
const drafts: Record<string, PlaybookConfig> = {}

function Editor({ book, fixed, onDraft }: { book: Playbook; fixed: { key: string; text: string }[]; onDraft: () => void }) {
  const [draft, keep] = useState<PlaybookConfig>(drafts[book.name] ?? book.config)
  const setDraft = (c: PlaybookConfig) => {
    keep(c)
    if (JSON.stringify(c) === JSON.stringify(book.config)) delete drafts[book.name]; else drafts[book.name] = c
    onDraft()
  }
  const [stage, setStage] = useState<Stage>('trigger')
  const [note, setNote] = useState('')
  const [box, setBox] = useState<'import' | 'versions' | 'review' | null>(null)
  const queries = useQueryClient()
  const toast = useToast()
  const url = `/ops/playbooks/${encodeURIComponent(book.name)}`
  const check = useMutation({ mutationFn: (config: object) => api<DraftCheck & { config?: PlaybookConfig }>(`${url}/check`, { body: { config } }) })
  const done = (b: Playbook) => { delete drafts[b.name]; onDraft(); queries.setQueryData(['playbook', b.name], b); queries.invalidateQueries({ queryKey: ['playbooks'] }); queries.invalidateQueries({ queryKey: ['studio'] }) }
  const publish = useMutation({ mutationFn: () => api<Playbook>(`${url}/publish`, { body: { config: draft, note: note.trim(), base: book.version } }), onSuccess: (b) => { toast(`${b.name} now runs version ${b.version}`); done(b) }, onError: (e) => toast(e.message, 'error') })
  const back = useMutation({ mutationFn: (version: number) => api<Playbook>(`${url}/rollback`, { body: { version, base: book.version } }), onSuccess: (b) => { toast(`Rolled back. This is version ${b.version}`); done(b) }, onError: (e) => toast(e.message, 'error') })
  const set = (c: Partial<PlaybookConfig>) => { setDraft({ ...draft, ...c }); check.reset() }
  const same = (k: keyof PlaybookConfig) => JSON.stringify(draft[k]) === JSON.stringify(book.config[k])
  const edited = (s: Stage) => FIELDS[s].some((k) => !same(k))
  const dirty = (Object.keys(FIELDS) as Stage[]).some(edited)
  const flip = <T,>(list: T[], x: T) => (list.includes(x) ? list.filter((y) => y !== x) : [...list, x])
  const review = (config: object) => check.mutate(config, { onSuccess: (r) => { if (r.config) setDraft(r.config); if (!r.problems.length) setBox('review') } })
  const reasons = Object.keys(REASON).length
  const allowed = ACTIONS.filter((a) => draft.actions[a.key])

  const stages: { key: Stage; label: string; icon: LucideIcon; lines: [string, string] }[] = [
    { key: 'trigger', label: 'Trigger', icon: PackageX, lines: [`${reasons - draft.desk_reasons.length} of ${reasons} failure types`, draft.desk_reasons.length ? `Desk takes ${draft.desk_reasons.length}` : 'All go to the agent'] },
    { key: 'conversation', label: 'Conversation', icon: MessagesSquare, lines: [`${draft.languages.length} of ${Object.keys(LANG).length} languages`, `Reminder after ${wait(draft.reminder_minutes)}`] },
    { key: 'validation', label: 'Validation', icon: ShieldCheck, lines: [`${fixed.length} fixed rules`, `Desk after ${draft.unclear_limit} unclear`] },
    { key: 'approval', label: 'Approval', icon: BadgeCheck, lines: [MODE[draft.mode].label, { shadow: 'Nothing reaches the TMS', assisted: 'A person approves', automated: "On the customer's yes" }[draft.mode]] },
    { key: 'action', label: 'TMS action', icon: Truck, lines: [`${allowed.length} of ${ACTIONS.length} changes`, allowed.length === ACTIONS.length ? 'All allowed' : 'The rest go to the desk'] },
  ]
  const at = stages.find((x) => x.key === stage)!
  const forms: Record<Stage, ReactNode> = {
    trigger: <Group legend="Which failures the agent handles" note="For the others the agent sends the first message, then a person takes over.">{Object.entries(REASON).map(([k, v]) => <Toggle key={k} on={!draft.desk_reasons.includes(k)} change={() => set({ desk_reasons: flip(draft.desk_reasons, k) })} label={v} note={draft.desk_reasons.includes(k) ? 'Goes to the desk' : undefined} />)}</Group>,
    conversation: (
      <div className="space-y-6">
        <Group legend="Languages">{(Object.keys(LANG) as Lang[]).map((l) => <Toggle key={l} on={draft.languages.includes(l)} change={() => set({ languages: flip(draft.languages, l) })} label={LANG[l]} />)}</Group>
        <Group legend="Tone">{([['formal', 'Neutral', '“Hello, …”'], ['warm', 'By first name', '“Hello Asha, …”, also in the reminder and the thank-you']] as const).map(([k, l, n]) => <Toggle key={k} type="radio" name="tone" on={draft.tone === k} change={() => set({ tone: k })} label={l} note={n} />)}</Group>
        <label className="block max-w-60"><span className="text-ink mb-1.5 block font-medium">Reminder after</span><select className="field" value={draft.reminder_minutes} onChange={(e) => set({ reminder_minutes: Number(e.target.value) })}>{[...new Set([30, 60, 120, 240, 480, 1440, draft.reminder_minutes])].sort((x, y) => x - y).map((m) => <option key={m} value={m}>{wait(m)}</option>)}</select></label>
      </div>
    ),
    validation: (
      <div className="space-y-6">
        <Group legend="When a customer disputes the attempt">{([['continue', 'Go on rebooking', 'The desk checks meanwhile'], ['desk', 'Hand over at once', 'A person takes the conversation']] as const).map(([k, l, n]) => <Toggle key={k} type="radio" name="disputes" on={draft.disputes === k} change={() => set({ disputes: k })} label={l} note={n} />)}</Group>
        <label className="block max-w-60"><span className="text-ink mb-1.5 block font-medium">Desk after unclear messages</span><select className="field" value={draft.unclear_limit} onChange={(e) => set({ unclear_limit: Number(e.target.value) })}>{[1, 2, 3].map((n) => <option key={n}>{n}</option>)}</select></label>
        <div><p className="text-ink mb-1.5 flex items-center gap-1.5 font-medium"><Lock size={14} aria-hidden="true" /> Fixed for every brand</p><ul className="divide-line border-line text-body divide-y border-y text-sm">{fixed.map((f) => <li key={f.key} className="py-1.5">{f.text}</li>)}</ul></div>
      </div>
    ),
    approval: <Group legend="How far the agent may go" cols="sm:grid-cols-1">{(Object.keys(MODE) as Mode[]).map((m) => <Toggle key={m} type="radio" name="mode" on={draft.mode === m} change={() => set({ mode: m })} label={MODE[m].label} note={MODE[m].text} />)}</Group>,
    action: <Group legend="Changes the agent may send">{ACTIONS.map((a) => <Toggle key={a.key} on={draft.actions[a.key]} change={() => set({ actions: { ...draft.actions, [a.key]: !draft.actions[a.key] } })} label={a.label} note={draft.actions[a.key] ? undefined : a.off} />)}</Group>,
  }
  return (
    <div className="space-y-4">
      <ol aria-label="Workflow" className="grid gap-2 lg:grid-cols-5 lg:gap-0">
        {stages.map((x, i) => {
          const on = x.key === stage
          return (
            <li key={x.key} className="flex min-w-0 lg:items-stretch">
              <button type="button" aria-pressed={on} onClick={() => setStage(x.key)} className={cx('bg-card relative flex min-w-0 flex-1 items-center gap-3 overflow-hidden rounded-lg border p-3.5 text-left transition-colors lg:block lg:p-4', on ? 'border-ink' : 'border-line hover:border-line-2')}>
                {on && <span aria-hidden="true" className="bg-sign absolute inset-x-0 top-0 h-1" />}
                <span className="flex items-center justify-between gap-2"><x.icon size={20} strokeWidth={1.8} className="text-ink" aria-hidden="true" />{edited(x.key) && <span className="max-lg:hidden"><Tag tone="info">Edited</Tag></span>}</span>
                <span className="block min-w-0 lg:mt-3">
                  <span className="sign text-ink block text-lg">{x.label}{edited(x.key) && <span className="text-info ml-2 font-sans text-xs lg:hidden">Edited</span>}</span>
                  <span className="text-body block truncate text-sm">{x.lines[0]}</span><span className="text-muted block truncate text-sm">{x.lines[1]}</span>
                </span>
              </button>
              {i < stages.length - 1 && <span aria-hidden="true" className="text-ink-3 grid w-7 shrink-0 place-items-center max-lg:hidden"><ChevronRight size={18} /></span>}
            </li>
          )
        })}
      </ol>
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_21rem]">
        <Panel title={at.label} note={`Step ${stages.indexOf(at) + 1} of 5`}>{forms[stage]}</Panel>
        <Panel title={dirty ? 'Your draft' : 'Published'} note={dirty ? 'not live yet' : undefined} action={<Tag tone={dirty ? 'info' : 'ok'}>{dirty ? `From version ${book.version}` : `Version ${book.version}`}</Tag>}>
          {dirty ? (
            <>
              <ul className="divide-line border-line divide-y border-y text-sm">{stages.filter((x) => edited(x.key)).flatMap((x) => FIELDS[x.key].filter((k) => !same(k)).map((k) => <li key={k} className="py-2"><span className="text-muted block text-xs">{x.label}</span><span className="text-muted line-through">{upper(shown(k, book.config[k]))}</span><span className="text-ink block font-medium">{upper(shown(k, draft[k]))}</span></li>))}</ul>
              {check.error && <p role="alert" className="text-bad mt-3">{check.error.message}</p>}
              {!!check.data?.problems.length && <div role="alert" className="bg-bad-soft mt-3 rounded-md px-3 py-2"><p className="text-bad font-medium">Cannot be published</p><ul className="text-ink text-sm">{check.data.problems.map((p) => <li key={p.field + p.problem}>{p.problem}</li>)}</ul></div>}
              <div className="mt-4 flex gap-2"><Button variant="sign" className="flex-1" busy={check.isPending} onClick={() => review(draft)}>Check and preview</Button><Button variant="ghost" onClick={() => { setDraft(book.config); check.reset() }}>Undo</Button></div>
            </>
          ) : (
            <dl className="text-sm [&>div]:flex [&>div]:justify-between [&>div]:gap-3 [&>div]:py-1">
              <div><dt className="text-muted">Shipments</dt><dd className="text-ink font-medium">{num(book.shipments)}</dd></div>
              <div><dt className="text-muted">By</dt><dd className="text-ink">{book.published_by ?? 'Starting settings'}</dd></div>
              {book.published_at && <div><dt className="text-muted">On</dt><dd className="text-ink">{dateTime(book.published_at)}</dd></div>}
            </dl>
          )}
          <div className="border-line -mx-2 mt-4 border-t pt-2">
            {([[History, `Versions and rollback (${book.versions.length})`, () => setBox('versions')], [Copy, 'Copy as JSON', () => navigator.clipboard.writeText(JSON.stringify(draft, null, 2)).then(() => toast('Configuration copied'), () => toast('The browser did not allow copying', 'error'))], [FileInput, 'Load JSON', () => setBox('import')]] as [LucideIcon, string, () => void][]).map(([Icon, l, f]) => <button key={l} type="button" onClick={f} className="hover:bg-canvas text-ink flex w-full items-center gap-2.5 rounded px-2 py-1.5 text-left text-sm"><Icon size={15} className="text-muted" aria-hidden="true" />{l}</button>)}
          </div>
        </Panel>
      </div>
      {box === 'import' && <Import onClose={() => setBox(null)} onUse={(c) => { setBox(null); review(c) }} />}
      {box === 'versions' && (
        <Dialog side title="Versions" sub={`${book.name}. Rolling back publishes the old settings as a new version.`} onClose={() => setBox(null)}>
          {!book.versions.length ? <p className="text-muted py-8 text-center">Only the starting settings so far</p> : (
            <ol className="divide-line divide-y">{book.versions.map((v) => (
              <li key={v.version} className="py-3 first:pt-0">
                <div className="flex min-h-8 items-center justify-between gap-3"><span className="text-ink font-medium">Version {v.version}{v.at && <span className="text-muted ml-2 text-sm font-normal">{v.by}, {dateTime(v.at)}</span>}</span>{v.version === book.version ? <Tag tone="ok">Running</Tag> : <Button small busy={back.isPending && back.variables === v.version} onClick={() => back.mutate(v.version)}>Roll back</Button>}</div>
                <p className="text-ink">{v.note}</p>{v.changes.length > 0 && <div className="mt-1 text-sm"><Changes items={v.changes} /></div>}
              </li>
            ))}</ol>
          )}
        </Dialog>
      )}
      {box === 'review' && check.data && (
        <Dialog side wide title="Check and publish" sub={`${book.name}. Six fixed conversations, played in the simulator.`} onClose={() => setBox(null)}>
          <div className="space-y-6">
            {check.data.warnings.map((w) => <p key={w} className="bg-warn-soft text-ink flex items-start gap-2 rounded-md px-3 py-2"><TriangleAlert size={16} className="text-warn mt-0.5 shrink-0" /> {w}</p>)}
            <section><h3 className="sign mb-1.5 text-lg">Changes</h3>{check.data.changes.length ? <Changes items={check.data.changes} /> : <p className="text-muted">Same as the published version</p>}</section>
            {check.data.changes.length > 0 && (
              <form className="bg-canvas flex flex-wrap items-end gap-2 rounded-md p-4" onSubmit={(e) => { e.preventDefault(); publish.mutate() }}>
                <label className="min-w-52 flex-1"><span className="text-ink mb-1 block font-medium">Why this change</span><input className="field" required minLength={3} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} /></label>
                <Button type="submit" variant="sign" busy={publish.isPending}>Publish version {book.version + 1}</Button>
                {check.data.changes.some((c) => c.field === 'mode') && <p className="text-muted w-full text-sm">More freedom runs the pre-deployment checks first.</p>}
              </form>
            )}
            <Preview check={check.data} />
          </div>
        </Dialog>
      )}
    </div>
  )
}
const upper = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)
const Group = ({ legend, note, cols = 'sm:grid-cols-2', children }: { legend: string; note?: string; cols?: string; children: ReactNode }) => <fieldset><legend className="text-ink mb-2 font-medium">{legend}</legend><div className={cx('grid gap-2', cols)}>{children}</div>{note && <p className="text-muted mt-2 text-sm">{note}</p>}</fieldset>

export default function Playbooks() {
  const [params, setParams] = useSearchParams()
  const [, redraw] = useState(0)
  const { data, error, isPending, refetch } = useQuery({ queryKey: ['playbooks'], queryFn: () => api<{ brands: { name: string; version: number; mode: Mode; shipments: number }[]; fixed: { key: string; text: string }[]; pilot_mode: Mode }>('/ops/playbooks') })
  const name = data?.brands.find((b) => b.name === params.get('brand'))?.name ?? data?.brands[0]?.name
  const { data: book, error: failed, refetch: again } = useQuery({ queryKey: ['playbook', name], queryFn: () => api<Playbook>(`/ops/playbooks/${encodeURIComponent(name!)}`), enabled: !!name })
  return (
    <>
      <PageHead title="Playbooks" sub="A new brand needs settings, not code">
        {name && <select aria-label="Brand" className="field h-8.5 w-auto text-sm font-medium" value={name} onChange={(e) => setParams({ brand: e.target.value }, { replace: true })}>{data!.brands.map((b) => <option key={b.name} value={b.name}>{b.name}, v{b.version}, {MODE[b.mode].label.toLowerCase()}{drafts[b.name] && ', draft'}</option>)}</select>}
      </PageHead>
      <div className="p-4 sm:p-6">
        {error && !data ? <Failed error={error} retry={refetch} /> : isPending ? <Skeleton className="h-96" /> : !name ? <Empty title="Brands appear with their first shipment" /> : failed ? <Failed error={failed} retry={again} /> : !book || book.name !== name ? <Skeleton className="h-96" /> : <Editor key={`${book.name}-${book.version}`} book={book} fixed={data.fixed} onDraft={() => redraw((n) => n + 1)} />}
        {data && data.brands.length > 1 && (
          <Panel className="mt-4" title="All brands" note={`${data.brands.length} on the same workflow`}>
            <ul className="grid gap-x-8 md:grid-cols-2">{data.brands.map((b) => (
              <li key={b.name}><button type="button" aria-current={b.name === name || undefined} onClick={() => setParams({ brand: b.name }, { replace: true })} className={cx('border-line -mx-2 grid w-[calc(100%+1rem)] grid-cols-[minmax(0,1fr)_minmax(3rem,5rem)_3rem_5.5rem] items-center gap-3 border-b px-2 py-2 text-left text-sm', b.name === name ? 'bg-sign-soft' : 'hover:bg-canvas')}>
                <span className="text-ink flex min-w-0 items-center gap-2 font-medium"><span className="truncate">{b.name}</span>{drafts[b.name] && <Tag tone="info">Draft</Tag>}</span><Bar value={b.shipments} max={Math.max(...data.brands.map((x) => x.shipments))} tone="ink" /><span className="text-right">{num(b.shipments)}</span><span className="text-muted">v{b.version}, {MODE[b.mode].label.toLowerCase()}</span>
              </button></li>
            ))}</ul>
          </Panel>
        )}
      </div>
    </>
  )
}
