import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDown, ChevronLeft, ChevronRight, MessageCircle, Search, X } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api, type QueuePage, type Row, type Scope } from '../api'
import { LANG, REASON, STATE, ago, dateTime, inr, num } from '../labels'
import { queuePlace } from '../nav'
import { Peek } from '../Peek'
import { ScopePicker, StateOf } from '../parts'
import { Button, Empty, Failed, Hint, PageHead, Skeleton, Tabs, cx, useToast } from '../ui'

const VIEWS = [
  { key: 'open', label: 'Open' },
  { key: 'desk', label: 'Needs desk' },
  { key: 'waiting', label: 'With agent' },
  { key: 'tms', label: 'Unconfirmed' },
  { key: 'resolved', label: 'Resolved' },
  { key: 'returned', label: 'Returns' },
  { key: 'closed', label: 'Closed' },
  { key: 'all', label: 'All' },
]

/** Lists opened from the overview's route. They get a tab only while they are open. */
const EXTRA = [{ key: 'contacted', label: 'Contacted' }, { key: 'booked', label: 'Re-attempt booked' }, { key: 'delivered', label: 'Delivered' }, { key: 'disputed', label: 'Open disputes' }, { key: 'approval', label: 'Recommendations' }]

const LEVEL = { high: 'bg-bad-mark', medium: 'bg-warn-mark', low: 'bg-line-2', none: 'bg-transparent' }

/** The score, with a gauge so the order can be read down the column. */
const Priority = ({ p }: { p: Row['priority'] }) => p.level === 'none' ? <span className="text-muted text-sm">Done</span> : (
  <span className="flex items-center gap-2" title={p.reasons[0]?.text}>
    <span className="text-ink w-6 text-right font-medium">{p.score}</span>
    <span className="bg-canvas-2 h-1.5 w-10 overflow-hidden rounded-full" aria-hidden="true"><span className={cx('block h-full rounded-full', LEVEL[p.level])} style={{ width: `${Math.min(100, p.score)}%` }} /></span>
    <span className="sr-only">{p.level}</span>
  </span>
)

/** Column heads that sort. The API has one direction for each, so a second click goes back to priority. */
function Head({ label, by, sort, set, className }: { label: string; by?: string; sort: string; set: (c: Record<string, string>) => void; className?: string }) {
  const on = by === sort
  return (
    <th scope="col" aria-sort={on ? (by === 'failed_oldest' ? 'ascending' : 'descending') : undefined} className={cx('px-2 py-0 font-medium whitespace-nowrap', className)}>
      {by ? <button type="button" onClick={() => set({ sort: on ? '' : by })} className={cx('hover:text-ink inline-flex h-9 items-center gap-1', on && 'text-ink')}>{label}<ArrowDown size={12} className={on ? '' : 'opacity-0'} aria-hidden="true" /></button> : label}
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
    <div role="region" aria-label="Selected shipments" className="rise on-ink bg-ink fixed inset-x-4 bottom-14 z-30 mx-auto flex w-fit max-w-full flex-wrap items-center gap-1 rounded-lg py-1.5 pr-1.5 pl-4 text-white shadow-(--shadow-pop) [&_button]:rounded-md [&_button]:px-3 [&_button]:py-1.5 [&_button]:font-medium [&_button:hover]:bg-white/12 [&_button:disabled]:opacity-50">
      <span className="mr-2">{num(rows.length)} selected{hidden > 0 && <span className="text-white/65">, {num(hidden)} not on this page</span>}</span>
      <button type="button" disabled={busy || !free.length} onClick={take}>{busy ? 'Taking over…' : `Take over${free.length < rows.length ? ` ${num(free.length)}` : ''}`}</button>
      <button type="button" onClick={() => navigator.clipboard.writeText(rows.map((r) => r.awb).join('\n')).then(() => toast('AWBs copied'), () => toast('The browser did not allow copying', 'error'))}>Copy AWBs</button>
      <button type="button" onClick={() => csv(rows)}>Export CSV</button>
      <button type="button" aria-label="Clear selection" onClick={clear}><X size={15} /></button>
    </div>
  )
}

function Pick({ label, value, onChange, options }: { label: string; value: string; onChange: (v: string) => void; options: [string, string][] }) {
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className={cx('field h-8.5 pl-2.5 text-sm sm:w-auto sm:max-w-44', value ? 'border-ink bg-sign-soft text-ink font-medium' : 'text-body')}>
      <option value="">{label}</option>
      {options.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
    </select>
  )
}

export function Queue() {
  const [params, setParams] = useSearchParams()
  const get = (k: string, fallback = '') => params.get(k) ?? fallback
  const view = get('view', 'open')
  const page = Number(get('page', '1')) || 1
  const [text, setText] = useState(get('q'))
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
  // The open inspection panel is part of the address, but not of what is listed.
  const open = params.get('peek')
  const query = new URLSearchParams(params)
  query.delete('peek')
  query.set('view', view)
  // Coming back from a shipment, the list is where it was left.
  const place = query.toString()
  useEffect(() => {
    const keep = () => sessionStorage.setItem('queue-scroll', JSON.stringify([place, window.scrollY]))
    window.addEventListener('scrollend', keep)
    return () => window.removeEventListener('scrollend', keep)
  }, [place])

  const set = (changes: Record<string, string>) =>
    setParams(
      () => {
        // From the address, not the last render: two filters set quickly must both stay.
        const next = new URLSearchParams(window.location.search)
        if (!('page' in changes) && !('peek' in changes)) next.delete('page')
        if (!('peek' in changes)) next.delete('peek')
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

  const rows = data?.rows
  const close = useCallback(() => set({ peek: '' }), []) // eslint-disable-line react-hooks/exhaustive-deps
  const step = useCallback((n: 1 | -1) => {
    const at = rows?.findIndex((r) => r.awb === open) ?? -1
    const next = rows?.[at + n]
    if (next) { set({ peek: next.awb }); document.getElementById(`row-${next.awb}`)?.scrollIntoView({ block: 'nearest' }) }
  }, [rows, open]) // eslint-disable-line react-hooks/exhaustive-deps
  const peek = (e: React.MouseEvent, awb: string) => { if (e.metaKey || e.ctrlKey || e.shiftKey || e.button) return; e.preventDefault(); set({ peek: awb === open ? '' : awb }) }
  // With the panel open there is less room, so the columns it repeats step aside.
  const aside = open ? 'hidden' : ''
  const wide = open ? 'hidden' : 'max-2xl:hidden'

  return (
    <div className={cx('bg-card min-h-dvh', open && 'xl:grid xl:grid-cols-[minmax(0,1fr)_26.5rem]')}>
      <div className="flex min-w-0 flex-col">
        <PageHead title="Queue"><ScopePicker value={get('scope', 'pilot') as Scope} onChange={(s) => set({ scope: s === 'pilot' ? '' : s })} /></PageHead>
        <div className="border-line border-b px-4 sm:px-6">
          <Tabs label="Queue views" value={view} onChange={(v) => set({ view: v })} items={[...VIEWS, ...EXTRA.filter((v) => v.key === view)].map((v) => ({ ...v, count: data?.counts[v.key], hot: v.key === 'desk' || v.key === 'tms' }))} />
        </div>
        <div className="border-line grid grid-cols-2 items-center gap-2 border-b px-4 py-2.5 sm:flex sm:flex-wrap sm:px-6">
          <div className="relative col-span-2 min-w-44 flex-1 lg:max-w-60">
            <Search size={14} className="text-faint absolute top-2.5 left-2.5" aria-hidden="true" />
            <input type="search" aria-label="Search shipments" placeholder="AWB, name, city, pincode" value={text} onChange={(e) => setText(e.target.value)} className="field h-8.5 pl-8 text-sm" />
          </div>
          <Pick {...filter('reason')} label="Reason" options={Object.entries(REASON)} />
          <Pick {...filter('state')} label="Status" options={Object.entries(STATE).map(([k, v]) => [k, v.label])} />
          <Pick {...filter('language')} label="Language" options={Object.entries(LANG)} />
          <Pick {...filter('brand')} label="Brand" options={(data?.brands ?? []).map((b) => [b, b])} />
          <Pick {...filter('replied')} label="Reply" options={[['true', 'Replied'], ['false', 'No reply yet']]} />
          {filters.length > 0 && <Button variant="ghost" small onClick={clear}><X size={14} /> Clear {filters.length}</Button>}
          <select aria-label="Sort" className={cx('field h-8.5 pl-2.5 text-sm sm:ml-auto sm:w-auto')} value={sort} onChange={(e) => set({ sort: e.target.value === 'priority' ? '' : e.target.value })}>
            <option value="priority">Highest priority</option>
            <option value="failed_oldest">Longest waiting</option>
            <option value="failed_newest">Newest failure</option>
            <option value="activity">Latest activity</option>
            <option value="amount">Order value</option>
          </select>
        </div>

        {error && !data ? (
          <div className="p-6"><Failed error={error} retry={refetch} /></div>
        ) : isPending ? (
          <div className="space-y-2 px-6 py-4">{Array.from({ length: 14 }, (_, i) => <Skeleton key={i} className="h-9" />)}</div>
        ) : !data.rows.length ? (
          <Empty title={filters.length ? 'No shipments match these filters' : 'Nothing in this view'} action={filters.length > 0 && <Button onClick={clear}>Clear filters</Button>} />
        ) : (
          <div className={cx('transition-opacity', isPlaceholderData && 'opacity-60')}>
            <table className="hidden w-full table-fixed text-left lg:table">
              <colgroup>
                <col className="w-11" /><col className="w-26" /><col className="w-38" /><col /><col className="w-31" /><col className={cx('w-21', aside)} /><col className={cx('w-29', wide)} /><col className="w-34" /><col className="w-21" /><col className={cx('w-[21%]', aside)} />
              </colgroup>
              <thead className="bg-card text-muted sticky top-0 z-20 text-xs shadow-[inset_0_-1px_0_var(--color-line)]">
                <tr>
                  <th className="py-0 pl-6"><input type="checkbox" aria-label="Select every shipment on this page" className="accent-ink block size-3.5" checked={allHere} onChange={(e) => pick(data.rows, e.target.checked)} /></th>
                  <Head label="Priority" by="priority" sort={sort} set={set} />
                  <Head label="AWB" sort={sort} set={set} />
                  <Head label="Customer" sort={sort} set={set} />
                  <Head label="Why it failed" sort={sort} set={set} />
                  <Head label="Language" sort={sort} set={set} className={aside} />
                  <Head label="Payment" by="amount" sort={sort} set={set} className={wide} />
                  <Head label="Status" sort={sort} set={set} />
                  <Head label="Waiting" by="failed_oldest" sort={sort} set={set} />
                  <Head label="Next" sort={sort} set={set} className={cx('pr-6', aside)} />
                </tr>
              </thead>
              <tbody className="divide-line divide-y">
                {data.rows.map((r) => (
                  <tr key={r.awb} id={`row-${r.awb}`} onClick={(e) => !(e.target as HTMLElement).closest('a, button, input, label') && set({ peek: r.awb === open ? '' : r.awb })} className={cx('h-10.5 cursor-pointer scroll-mt-10 [&>td]:truncate [&>td]:px-2', open === r.awb ? 'bg-sign-soft shadow-[inset_4px_0_0_var(--color-sign)]' : picked[r.awb] ? 'bg-canvas-2' : 'hover:bg-canvas')}>
                    <td className="!px-0"><label className="grid h-10 w-11 cursor-pointer place-items-center pl-3"><input type="checkbox" aria-label={`Select ${r.awb}`} className="accent-ink size-3.5" checked={!!picked[r.awb]} onChange={(e) => pick([r], e.target.checked)} /></label></td>
                    <td><Priority p={r.priority} /></td>
                    <td><Link to={`/shipments/${r.awb}`} onClick={(e) => peek(e, r.awb)} className="text-ink font-mono text-sm hover:underline">{r.awb}</Link></td>
                    <td title={`${r.name_masked}, ${r.city} ${r.pincode}`}><span className="text-ink font-medium">{r.name_masked}</span> <span className="text-muted text-sm">{r.city}</span>{r.unread > 0 && !r.done && <MessageCircle size={13} className="text-warn-mark ml-1.5 inline" aria-label={`${r.unread} unanswered`} />}</td>
                    <td title={r.remark}>{REASON[r.reason] ?? r.reason}</td>
                    <td className={aside}>{LANG[r.language]}</td>
                    <td className={wide}><span className="text-ink">{inr(r.amount)}</span> <span className="text-muted text-xs">{r.payment_mode === 'COD' ? 'COD' : 'online'}</span></td>
                    <td className="text-sm"><StateOf r={r} /></td>
                    <td className="text-sm" title={r.attempted_at ? `Attempt ${r.attempt_no} failed ${dateTime(r.attempted_at)}` : undefined}>{r.done ? <span className="text-muted">Closed</span> : r.unread > 0 && r.last_customer_at ? <span className="text-warn font-medium" title={`The customer wrote ${dateTime(r.last_customer_at)}`}>{ago(r.last_customer_at)}</span> : ago(r.attempted_at)}</td>
                    <td className={cx('!pr-6 text-sm', aside, r.needs_human && 'text-ink font-medium')} title={r.needs_human?.reason ?? r.next_action}>{r.next_action}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <ul className="divide-line divide-y lg:hidden">
              {data.rows.map((r) => (
                <li key={r.awb} id={`row-m-${r.awb}`}>
                  <Link to={`/shipments/${r.awb}`} onClick={(e) => peek(e, r.awb)} className="grid grid-cols-[4px_minmax(0,1fr)] gap-3 px-4 py-3">
                    <span aria-hidden="true" className={cx('rounded-full', LEVEL[r.priority.level])} />
                    <span className="min-w-0">
                      <span className="flex items-center justify-between gap-2"><span className="text-ink truncate font-medium">{r.name_masked}, {r.city}</span><span className="text-sm"><StateOf r={r} /></span></span>
                      <span className="mt-0.5 flex justify-between gap-3 text-sm"><span>{REASON[r.reason]} · {inr(r.amount)}</span><span className="text-muted">{r.done ? 'Closed' : ago(r.attempted_at)}</span></span>
                      <span className="text-muted mt-0.5 flex justify-between text-xs"><span className="font-mono">{r.awb}</span>{!r.done && <span>Priority {r.priority.score}</span>}</span>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        )}
        {data && data.total > 0 && (
          <footer className="border-line text-muted bg-card sticky bottom-0 z-10 mt-auto flex items-center justify-between gap-3 border-t px-4 py-2 text-sm sm:px-6">
            <span className="flex items-center gap-1.5">How priority works <Hint up>Points for recorded facts: waiting time, an unanswered message, a hand-over, order value. It predicts nothing. Open a row to see its points. A time in orange is an unanswered message.</Hint></span>
            <span className="flex items-center gap-1">
              <span className="mr-2">{num((page - 1) * data.per_page + 1)}–{num(Math.min(page * data.per_page, data.total))} of {num(data.total)}</span>
              <Button small aria-label="Previous page" className="px-2" disabled={page <= 1} onClick={() => set({ page: String(page - 1) })}><ChevronLeft size={16} /></Button>
              <Button small aria-label="Next page" className="px-2" disabled={page >= pages} onClick={() => set({ page: String(page + 1) })}><ChevronRight size={16} /></Button>
            </span>
          </footer>
        )}
      </div>
      {open && <Peek awb={open} close={close} step={step} />}
      {chosen.length > 0 && <Selected rows={chosen} hidden={chosen.filter((r) => !here.has(r.awb)).length} clear={() => setPicked({})} />}
    </div>
  )
}
