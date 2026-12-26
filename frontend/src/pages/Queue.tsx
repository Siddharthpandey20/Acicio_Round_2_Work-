import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDown, ChevronDown, ChevronLeft, ChevronRight, MessageCircle, Search, X } from 'lucide-react'
import { Fragment, useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { api, type QueuePage, type Row, type Scope } from '../api'
import { LANG, REASON, STATE, ago, dateTime, inr, num } from '../labels'
import { queuePlace } from '../nav'
import { Button, Empty, Failed, PageHead, Skeleton, Tabs, cx, useToast } from '../ui'
import { ScopePicker, StateTag } from './Overview'

const VIEWS = [
  { key: 'open', label: 'Open' },
  { key: 'desk', label: 'Needs desk' },
  { key: 'waiting', label: 'With the agent' },
  { key: 'tms', label: 'TMS unconfirmed' },
  { key: 'resolved', label: 'Resolved' },
  { key: 'returned', label: 'Returns' },
  { key: 'closed', label: 'Closed' },
  { key: 'all', label: 'All' },
]

/** Lists opened from the overview's route. They get a tab only while they are open. */
const EXTRA = [{ key: 'contacted', label: 'Contacted' }, { key: 'booked', label: 'Re-attempt booked' }, { key: 'delivered', label: 'Delivered' }, { key: 'disputed', label: 'Open disputes' }, { key: 'approval', label: 'Recommendations' }]

const LEVEL = { high: 'bg-red', medium: 'bg-amber-mark', low: 'bg-line-2', none: 'bg-transparent' }

function Priority({ p, open, toggle, wide }: { p: Row['priority']; open: boolean; toggle: () => void; wide?: boolean }) {
  if (p.level === 'none') return <span className="text-muted">Done</span>
  return (
    <button type="button" aria-expanded={open} title={p.reasons[0]?.text} onClick={toggle} className="group text-ink inline-flex items-center align-middle gap-1.5 text-left">
      <span className={cx('h-4 w-[3px] shrink-0 rounded-full', LEVEL[p.level])} aria-hidden="true" />
      <span className="capitalize">{p.level}</span><span className="text-muted">{p.score}</span>
      {wide && <span className="text-muted text-[0.8125rem]">{p.reasons[0]?.text}</span>}
      <ChevronDown size={12} className={cx('text-faint transition-transform', open && 'rotate-180')} aria-hidden="true" />
    </button>
  )
}

/** Column heads that sort. The API has one direction for each, so a second click goes back to priority. */
function Head({ label, by, sort, set, className }: { label: string; by?: string; sort: string; set: (c: Record<string, string>) => void; className?: string }) {
  const on = by === sort
  return (
    <th scope="col" aria-sort={on ? (by === 'failed_oldest' ? 'ascending' : 'descending') : undefined} className={cx('px-2 py-0 font-medium whitespace-nowrap', className)}>
      {by ? <button type="button" onClick={() => set({ sort: on ? '' : by })} className={cx('hover:text-ink inline-flex h-8.5 items-center gap-1', on && 'text-ink')}>{label}<ArrowDown size={12} className={on ? '' : 'opacity-0'} aria-hidden="true" /></button> : label}
    </th>
  )
}

function csv(rows: Row[]) {
  const cell = (v: unknown) => { const t = String(v ?? ''); return `"${(/^[=+\-@]/.test(t) ? `'${t}` : t).replaceAll('"', '""')}"` }
  const lines = [['AWB', 'Customer', 'City', 'Pincode', 'Brand', 'Reason', 'Payment', 'Amount', 'Language', 'Status', 'Next action', 'Priority', 'Failed at'],
    ...rows.map((r) => [r.awb, r.name_masked, r.city, r.pincode, r.brand, REASON[r.reason] ?? r.reason, r.payment_mode, r.amount, LANG[r.language], r.takeover ? `With ${r.takeover.by}` : r.needs_human ? 'Needs the desk' : (STATE[r.state]?.label ?? r.state), r.next_action, r.priority.score, r.attempted_at])]
  const url = URL.createObjectURL(new Blob(['\ufeff' + lines.map((l) => l.map(cell).join(',')).join('\n')], { type: 'text/csv' }))
  Object.assign(document.createElement('a'), { href: url, download: 'rescue-desk-shipments.csv' }).click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function Selected({ rows, hidden, clear }: { rows: Row[]; hidden: number; clear: () => void }) {
  const toast = useToast()
  const queries = useQueryClient()
  const [busy, setBusy] = useState(false)
  const free = rows.filter((r) => !r.takeover && !r.done && r.state !== 'OPTED_OUT')
  const take = async () => {
    setBusy(true)
    let ok = 0
    // One at a time: each takes a lock on its shipment and writes to its timeline.
    for (const r of free) await api(`/ops/shipments/${r.awb}/takeover`, { method: 'POST', body: {} }).then(() => ok++, () => {})
    setBusy(false)
    toast(ok === free.length ? `You have ${num(ok)} ${ok === 1 ? 'conversation' : 'conversations'}. The agent is paused there.` : `Took over ${num(ok)} of ${num(free.length)}. The others could not be taken over.`, ok === free.length ? 'ok' : 'error')
    queries.invalidateQueries({ queryKey: ['queue'] })
    queries.invalidateQueries({ queryKey: ['overview'] })
    clear()
  }
  return (
    <div role="region" aria-label="Selected shipments" className="rise bg-ink fixed inset-x-4 bottom-5 z-40 mx-auto flex w-fit max-w-full flex-wrap items-center gap-1 rounded-lg py-1.5 pr-1.5 pl-4 text-white shadow-lg [&_button]:rounded-md [&_button]:px-3 [&_button]:py-1.5 [&_button]:font-medium [&_button:hover]:bg-white/12 [&_button:disabled]:opacity-50">
      <span className="mr-2">{num(rows.length)} selected{hidden > 0 && <span className="text-white/65">, {num(hidden)} not on this page</span>}</span>
      <button type="button" disabled={busy || !free.length} onClick={take}>{busy ? 'Taking over…' : `Take over${free.length < rows.length ? ` ${num(free.length)}` : ''}`}</button>
      <button type="button" onClick={() => navigator.clipboard.writeText(rows.map((r) => r.awb).join('\n')).then(() => toast('AWBs copied'), () => toast('The browser did not allow copying', 'error'))}>Copy AWBs</button>
      <button type="button" onClick={() => csv(rows)}>Export CSV</button>
      <button type="button" aria-label="Clear selection" onClick={clear}><X size={15} /></button>
    </div>
  )
}

const Why = ({ p }: { p: Row['priority'] }) => (
  <ul className="max-w-md space-y-0.5 text-[0.8125rem]">
    {p.reasons.map((r) => <li key={r.text} className="flex justify-between gap-6"><span>{r.text}</span><span className="text-muted">+{r.points}</span></li>)}
    <li className="border-line-2 text-ink flex justify-between gap-6 border-t pt-1 font-medium"><span>Priority score</span><span>{p.score}</span></li>
  </ul>
)

function Pick({ label, value, onChange, options }: { label: string; value: string; onChange: (v: string) => void; options: [string, string][] }) {
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className={cx('field h-8.5 pl-2.5 text-[0.8125rem] sm:w-auto sm:max-w-36', value && 'border-ink text-ink font-medium')}>
      <option value="">{label}</option>
      {options.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
    </select>
  )
}

export function Queue() {
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const get = (k: string, fallback = '') => params.get(k) ?? fallback
  const view = get('view', 'open')
  const page = Number(get('page', '1')) || 1
  const [text, setText] = useState(get('q'))
  const [why, setWhy] = useState<string | null>(null)
  const [picked, setPicked] = useState<Record<string, Row>>({})

  // The address decides what is listed. When it changes, from here or the sidebar, the search box follows
  // and the selection is dropped, so an action never reaches rows from another list.
  const q = get('q')
  const list = ['view', 'scope', 'reason', 'language', 'brand', 'state', 'replied', 'q'].map((k) => get(k)).join('|')
  const [shown, setShown] = useState({ q, list })
  if (shown.list !== list) {
    setShown({ q, list })
    setPicked({})
    if (shown.q !== q) setText(q)
  }
  useEffect(() => queuePlace.set(params.toString()), [params])
  // Coming back from a shipment, the list is where it was left.
  const place = params.toString()
  useEffect(() => {
    const keep = () => sessionStorage.setItem('queue-scroll', JSON.stringify([place, window.scrollY]))
    window.addEventListener('scrollend', keep)
    return () => window.removeEventListener('scrollend', keep)
  }, [place])

  const set = (changes: Record<string, string>) =>
    setParams(
      (old) => {
        const next = new URLSearchParams(old)
        if (!('page' in changes)) next.delete('page')
        for (const [k, v] of Object.entries(changes)) v ? next.set(k, v) : next.delete(k)
        return next
      },
      { replace: true },
    )

  useEffect(() => {
    if (text === get('q')) return
    const t = setTimeout(() => set({ q: text }), 250)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text])

  const query = new URLSearchParams(params)
  query.set('view', view)
  const { data, error, isPending, isPlaceholderData, refetch } = useQuery({
    queryKey: ['queue', query.toString()],
    queryFn: () => api<QueuePage>(`/ops/shipments?${query}`),
    refetchInterval: 10_000,
    placeholderData: keepPreviousData,
  })

  const ready = !!data
  useEffect(() => {
    const [where, y] = JSON.parse(sessionStorage.getItem('queue-scroll') ?? '["",0]') as [string, number]
    if (ready && y && where === place) window.scrollTo(0, y)
    // Only when the list first appears, not on every refresh.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready])

  const filters = ['reason', 'language', 'brand', 'state', 'replied', 'q'].filter((k) => params.get(k))
  const clear = () => {
    setText('')
    set(Object.fromEntries(filters.map((f) => [f, ''])))
  }
  const filter = (name: string) => ({ value: get(name), onChange: (v: string) => set({ [name]: v }) })
  const pages = data ? Math.max(1, Math.ceil(data.total / data.per_page)) : 1

  const sort = get('sort', 'priority')
  const here = new Map(data?.rows.map((r) => [r.awb, r]))
  const chosen = Object.values(picked).map((r) => here.get(r.awb) ?? r)
  const allHere = !!data?.rows.length && data.rows.every((r) => picked[r.awb])
  const pick = (rows: Row[], on: boolean) => setPicked((old) => {
    const next = { ...old }
    for (const r of rows) { if (on) next[r.awb] = r; else delete next[r.awb] }
    return next
  })

  return (
    <>
      <PageHead title="NDR queue">
        <ScopePicker value={get('scope', 'pilot') as Scope} onChange={(s) => set({ scope: s === 'pilot' ? '' : s })} />
      </PageHead>
      <div className="border-line border-b px-2 sm:px-4">
        <Tabs label="Queue views" value={view} onChange={(v) => set({ view: v })} items={[...VIEWS, ...EXTRA.filter((v) => v.key === view)].map((v) => ({ ...v, count: data?.counts[v.key] }))} />
      </div>
      <div className="border-line grid grid-cols-2 items-center gap-2 border-b px-4 py-2.5 sm:flex sm:flex-wrap sm:px-6">
        <div className="relative col-span-2 min-w-48 flex-1 lg:max-w-60">
          <Search size={14} className="text-faint absolute top-2.5 left-2.5" aria-hidden="true" />
          <input type="search" aria-label="Search shipments" placeholder="AWB, name, city, pincode" value={text} onChange={(e) => setText(e.target.value)} className="field h-8.5 pl-8 text-[0.8125rem]" />
        </div>
        <Pick {...filter('reason')} label="Any reason" options={Object.entries(REASON)} />
        <Pick {...filter('language')} label="Any language" options={Object.entries(LANG)} />
        <Pick {...filter('state')} label="Any status" options={Object.entries(STATE).map(([k, v]) => [k, v.label])} />
        <Pick {...filter('brand')} label="Any brand" options={(data?.brands ?? []).map((b) => [b, b])} />
        <Pick {...filter('replied')} label="Replied or not" options={[['true', 'Customer replied'], ['false', 'No reply yet']]} />
        <select aria-label="Sort" className="field h-8.5 pl-2.5 text-[0.8125rem] sm:w-auto" value={sort} onChange={(e) => set({ sort: e.target.value === 'priority' ? '' : e.target.value })}>
          <option value="priority">Sort: priority</option>
          <option value="failed_oldest">Sort: longest waiting</option>
          <option value="failed_newest">Sort: newest failure</option>
          <option value="activity">Sort: latest activity</option>
          <option value="amount">Sort: order value</option>
        </select>
        {filters.length > 0 && <Button variant="ghost" className="h-8.5" onClick={clear}><X size={14} /> Clear</Button>}
      </div>

      {error && !data ? (
        <div className="p-6"><Failed error={error} retry={refetch} /></div>
      ) : isPending ? (
        <div className="space-y-2 px-6 py-4">{Array.from({ length: 14 }, (_, i) => <Skeleton key={i} className="h-8" />)}</div>
      ) : !data.rows.length ? (
        <Empty title={filters.length ? 'No shipments match these filters' : 'Nothing in this view'} action={filters.length > 0 && <Button onClick={clear}>Clear filters</Button>}>
          {view === 'desk' && !filters.length && 'Conversations appear here when the agent hands one over.'}
        </Empty>
      ) : (
        <div className={cx('overflow-x-auto transition-opacity', isPlaceholderData && 'opacity-60')}>
          <table className="hidden w-full min-w-[60rem] table-fixed text-left lg:table">
            <colgroup>
              <col className="w-11" /><col className="w-27" /><col className="w-33" /><col className="w-[16%]" /><col className="w-28" /><col className="w-20" /><col className="w-26 max-2xl:hidden" /><col className="w-32" /><col className="w-22" /><col />
            </colgroup>
            <thead className="text-muted text-xs">
              <tr className="border-line border-b">
                <th className="py-0 pl-6"><input type="checkbox" aria-label="Select every shipment on this page" className="accent-ink block size-3.5" checked={allHere} onChange={(e) => pick(data.rows, e.target.checked)} /></th>
                <Head label="Priority" by="priority" sort={sort} set={set} />
                <Head label="AWB" sort={sort} set={set} />
                <Head label="Customer" sort={sort} set={set} />
                <Head label="Why it failed" sort={sort} set={set} />
                <Head label="Language" sort={sort} set={set} />
                <Head label="Payment" by="amount" sort={sort} set={set} className="max-2xl:hidden" />
                <Head label="Status" sort={sort} set={set} />
                <Head label="Waiting" by="failed_oldest" sort={sort} set={set} />
                <Head label="Next action" sort={sort} set={set} className="pr-6" />
              </tr>
            </thead>
            <tbody className="divide-line divide-y">
              {data.rows.map((r) => (
                <Fragment key={r.awb}>
                  <tr onClick={(e) => !(e.target as HTMLElement).closest('a, button, input, label') && navigate(`/shipments/${r.awb}`)} className={cx('h-10 cursor-pointer [&>td]:truncate [&>td]:px-2', picked[r.awb] ? 'bg-teal-soft/50' : 'hover:bg-paper')}>
                    <td className="!px-0"><label className="grid h-10 w-11 cursor-pointer place-items-center pl-3"><input type="checkbox" aria-label={`Select ${r.awb}`} className="accent-ink size-3.5" checked={!!picked[r.awb]} onChange={(e) => pick([r], e.target.checked)} /></label></td>
                    <td><Priority p={r.priority} open={why === r.awb} toggle={() => setWhy(why === r.awb ? null : r.awb)} /></td>
                    <td><Link to={`/shipments/${r.awb}`} className="text-ink font-mono text-[0.78125rem] font-medium hover:underline">{r.awb}</Link></td>
                    <td title={`${r.name_masked}, ${r.city} ${r.pincode}`}><span className="text-ink">{r.name_masked}</span> <span className="text-muted text-[0.8125rem]">{r.city}</span>{r.unread > 0 && !r.done && <MessageCircle size={13} className="text-amber ml-1.5 inline" aria-label={`${r.unread} unanswered`} />}</td>
                    <td title={r.remark}>{REASON[r.reason] ?? r.reason}</td>
                    <td>{LANG[r.language]}</td>
                    <td className="max-2xl:hidden"><span className="text-ink">{inr(r.amount)}</span> <span className="text-muted text-xs">{r.payment_mode === 'COD' ? 'COD' : 'online'}</span></td>
                    <td><StateTag state={r.state} takeover={r.takeover} desk={!!r.needs_human} /></td>
                    <td title={r.attempted_at ? `Attempt ${r.attempt_no} failed ${dateTime(r.attempted_at)}` : undefined}>{r.done ? <span className="text-muted">Closed</span> : r.unread > 0 && r.last_customer_at ? <span className="text-amber" title={`The customer wrote ${dateTime(r.last_customer_at)}`}>{ago(r.last_customer_at)}</span> : ago(r.attempted_at)}</td>
                    <td className={cx('!pr-6', r.needs_human ? 'text-ink font-medium' : 'text-body')} title={r.needs_human?.reason ?? r.next_action}>{r.next_action}</td>
                  </tr>
                  {why === r.awb && <tr className="bg-paper"><td colSpan={10} className="py-3 pr-6 pl-[3.25rem]"><Why p={r.priority} /></td></tr>}
                </Fragment>
              ))}
            </tbody>
          </table>
          <ul className="divide-line divide-y lg:hidden">
            {data.rows.map((r) => (
              <li key={r.awb} className="px-4 py-3">
                <Link to={`/shipments/${r.awb}`} className="block">
                  <span className="flex items-center justify-between gap-2"><span className="text-ink font-medium">{r.name_masked}, {r.city}</span><StateTag state={r.state} takeover={r.takeover} desk={!!r.needs_human} /></span>
                  <span className="mt-1 flex justify-between"><span>{REASON[r.reason]}</span><span className="text-muted">{ago(r.attempted_at)}</span></span>
                  <span className="text-muted mt-0.5 flex justify-between text-xs"><span className="font-mono">{r.awb}</span><span>{inr(r.amount)} {r.payment_mode === 'COD' ? 'COD' : 'prepaid'}</span></span>
                </Link>
                <div className="mt-2"><Priority wide p={r.priority} open={why === r.awb} toggle={() => setWhy(why === r.awb ? null : r.awb)} />{why === r.awb && <div className="mt-2"><Why p={r.priority} /></div>}</div>
              </li>
            ))}
          </ul>
        </div>
      )}
      {data && data.total > 0 && (
        <footer className="border-line text-muted flex flex-wrap items-center justify-between gap-3 border-t px-4 py-2.5 text-[0.8125rem] sm:px-6">
          <span>Priority adds points for recorded facts and predicts nothing. Waiting counts from the failed attempt, or from the customer's unanswered message, in amber.</span>
          <span className="flex items-center gap-1">
            <span className="mr-2">{num((page - 1) * data.per_page + 1)} to {num(Math.min(page * data.per_page, data.total))} of {num(data.total)}</span>
            <Button aria-label="Previous page" className="h-8 px-2" disabled={page <= 1} onClick={() => set({ page: String(page - 1) })}><ChevronLeft size={16} /></Button>
            <Button aria-label="Next page" className="h-8 px-2" disabled={page >= pages} onClick={() => set({ page: String(page + 1) })}><ChevronRight size={16} /></Button>
          </span>
        </footer>
      )}
      {chosen.length > 0 && <Selected rows={chosen} hidden={chosen.filter((r) => !here.has(r.awb)).length} clear={() => setPicked({})} />}
    </>
  )
}
