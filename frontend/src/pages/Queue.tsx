import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDown, ChevronLeft, ChevronRight, Search, SlidersHorizontal, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router'
import { api, isNumber, useCaller, useSession, type QueuePage, type Row, type Scope } from '../api'
import { LANG, REASON, ago, dateTime, inr, num } from '../labels'
import { queuePlace } from '../nav'
import { Peek } from '../Peek'
import { DeskNote, SOURCE, ScopePicker, StateOf, slotText, standing } from '../parts'
import { Button, Dialog, Empty, Failed, Hint, Kbd, PageHead, Skeleton, Tabs, cx, useToast } from '../ui'

/** Every shipment is in exactly one of the first six. Disputes run across them. */
const VIEWS = [
  { key: 'desk', label: 'Needs desk' },
  { key: 'waiting', label: 'With agent' },
  { key: 'tms', label: 'Unconfirmed' },
  { key: 'resolved', label: 'Resolved' },
  { key: 'returned', label: 'Returns' },
  { key: 'closed', label: 'Closed' },
  { key: 'all', label: 'All' },
  { key: 'disputed', label: 'Disputes' },
]

/** Lists opened from another page. They get a tab only while they are open. */
const EXTRA = [{ key: 'open', label: 'All open' }, { key: 'contacted', label: 'Contacted' }, { key: 'changed', label: 'Change accepted' }, { key: 'booked', label: 'Re-attempt booked' }, { key: 'delivered', label: 'Delivered' }, { key: 'approval', label: 'Recommendations' }]

const STEPS: [string, string][] = [['new', 'Not contacted'], ['no_reply', 'No reply yet'], ['CONFIRMING_ACTION', 'Awaiting yes'], ['COLLECTING_SLOT', 'Choosing a slot'], ['COLLECTING_ADDRESS', 'Needs address'], ['COLLECTING_LANDMARK', 'Needs landmark'], ['changed', 'Changed, no slot yet'], ['OPTED_OUT', 'Opted out']]
/** Filters that only links set. */
const LINKED: Record<string, string> = { 'talking,no_reply': 'Waiting for the customer' }

const LEVEL = { high: 'bg-bad-mark', medium: 'bg-warn-mark', low: 'bg-line-2', none: 'bg-transparent' }

/** The score, with a gauge so the order can be read down the column. */
const Priority = ({ p, bare }: { p: Row['priority']; bare?: boolean }) => p.level === 'none' ? <span className="text-muted text-sm">Done</span> : (
  <span className="flex items-center gap-2" title={p.reasons[0]?.text}>
    <span className="text-ink w-6 text-right font-medium">{p.score}</span>
    <span className={cx('bg-canvas-2 h-1.5 w-10 overflow-hidden rounded-full max-[90rem]:hidden', bare && 'hidden')} aria-hidden="true"><span className={cx('block h-full rounded-full', LEVEL[p.level])} style={{ width: `${Math.min(100, p.score)}%` }} /></span>
    <span className="sr-only">{p.level}</span>
  </span>
)

/** Column heads that sort. The API has one direction for each, so a second click goes back to priority. */
function Head({ label, by, sort, set, className }: { label: string; by?: string; sort: string; set: (c: Record<string, string>) => void; className?: string }) {
  const on = by === sort
  return (
    <th scope="col" aria-sort={on ? (by === 'failed_oldest' || by === 'waiting' ? 'ascending' : 'descending') : undefined} className={cx('px-2 py-0 leading-4 font-medium', className)}>
      {by ? <button type="button" onClick={() => set({ sort: on ? '' : by })} className={cx('hover:text-ink inline-flex min-h-9 items-center gap-1 text-left', on && 'text-ink')}>{label}<ArrowDown size={12} className={on ? '' : 'opacity-0'} aria-hidden="true" /></button> : label}
    </th>
  )
}

function csv(rows: Row[]) {
  const cell = (v: unknown) => { const t = String(v ?? ''); return `"${(/^[=+\-@]/.test(t) ? `'${t}` : t).replaceAll('"', '""')}"` }
  const lines = [['AWB', 'Customer', 'City', 'Pincode', 'Brand', 'Reason', 'Payment', 'Amount', 'Language', 'Status', 'Owner', 'Dispute', 'Next action', 'Desk note', 'Priority', 'Customer waiting since', 'Failed at'],
    ...rows.map((r) => [r.awb, r.name_masked, r.city, r.pincode, r.brand, REASON[r.reason] ?? r.reason, r.payment_mode, r.amount, LANG[r.language], standing(r).label, r.takeover?.by, r.dispute_open ? 'Open' : '', r.next_action, r.desk_note?.text, r.priority.score, r.waiting_since, r.attempted_at])]
  const url = URL.createObjectURL(new Blob(['\ufeff' + lines.map((l) => l.map(cell).join(',')).join('\n')], { type: 'text/csv' }))
  Object.assign(document.createElement('a'), { href: url, download: 'rescue-desk-shipments.csv' }).click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function Selected({ rows, hidden, clear }: { rows: Row[]; hidden: number; clear: () => void }) {
  const toast = useToast()
  const queries = useQueryClient()
  const me = useSession().data?.name
  const [busy, setBusy] = useState(false)
  const [asking, setAsking] = useState(false)
  const active = rows.filter((r) => !r.done && r.state !== 'OPTED_OUT')
  const free = active.filter((r) => !r.takeover)
  const mine = active.filter((r) => r.takeover?.by === me)
  const theirs = active.filter((r) => r.takeover && r.takeover.by !== me)
  const names = [...new Set(theirs.map((r) => r.takeover!.by))].join(' and ')
  const each = async (list: Row[], path: string, body: (r: Row) => object, done: (n: number) => string) => {
    setBusy(true)
    let ok = 0
    // One at a time: each takes a lock on its shipment and writes to its timeline.
    for (const r of list) await api(`/ops/shipments/${r.awb}/${path}`, { method: 'POST', body: body(r) }).then(() => ok++, () => {})
    setBusy(false)
    setAsking(false)
    toast(ok === list.length ? done(ok) : `Done for ${num(ok)} of ${num(list.length)}. The others have changed since. Look at them again.`, ok === list.length ? 'ok' : 'error')
    queries.invalidateQueries({ queryKey: ['queue'] })
    queries.invalidateQueries({ queryKey: ['overview'] })
    queries.invalidateQueries({ queryKey: ['shipment'] })
    clear()
  }
  const take = (list: Row[]) => each(list, 'takeover', (r) => (r.takeover ? { from: r.takeover.by } : {}), (n) => `You have ${num(n)} ${n === 1 ? 'conversation' : 'conversations'}. The agent is paused there.`)
  const can = free.length + theirs.length
  return (
    <>
      <div role="region" aria-label="Selected shipments" className="rise on-ink bg-ink fixed inset-x-4 bottom-14 z-30 mx-auto flex w-fit max-w-full flex-wrap items-center gap-1 rounded-lg py-1.5 pr-1.5 pl-4 text-white shadow-(--shadow-pop) [&_button]:rounded-md [&_button]:px-3 [&_button]:py-1.5 [&_button]:font-medium [&_button:hover]:bg-white/12 [&_button:disabled]:opacity-50">
        <span className="mr-2">{num(rows.length)} selected{hidden > 0 && <span className="text-white/65">, {num(hidden)} not on this page</span>}</span>
        <button type="button" disabled={busy || !can} onClick={() => (theirs.length ? setAsking(true) : take(free))}>{busy ? 'Working…' : `Take over${can < rows.length && can ? ` ${num(can)}` : ''}`}</button>
        {mine.length > 0 && <button type="button" disabled={busy} onClick={() => each(mine, 'release', () => ({ desk: true }), (n) => `${num(n)} returned to the desk queue`)}>Return {num(mine.length)} to the desk queue</button>}
        <button type="button" onClick={() => navigator.clipboard.writeText(rows.map((r) => r.awb).join('\n')).then(() => toast('AWBs copied'), () => toast('The browser did not allow copying', 'error'))}>Copy AWBs</button>
        <button type="button" onClick={() => csv(rows)}>Export CSV</button>
        <button type="button" aria-label="Clear selection" onClick={clear}><X size={15} /></button>
      </div>
      {asking && (
        <Dialog title={`Take over from ${names}?`} onClose={() => setAsking(false)}>
          <p>{theirs.length === can ? (can === 1 ? 'This conversation is' : `All ${num(can)} conversations are`) : `${num(theirs.length)} of the ${num(can)} conversations ${theirs.length === 1 ? 'is' : 'are'}`} with {names}. After this only you can reply there. The timeline keeps both names.</p>
          <div className="mt-4 flex flex-wrap justify-end gap-2">
            {free.length > 0 && <Button busy={busy} onClick={() => take(free)}>Only the {num(free.length)} nobody has</Button>}
            <Button variant="primary" busy={busy} onClick={() => take([...free, ...theirs])}>Take over {num(can)}</Button>
          </div>
        </Dialog>
      )}
    </>
  )
}

function Pick({ label, value, onChange, options }: { label: string; value: string; onChange: (v: string) => void; options: [string, string][] }) {
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className={cx('field h-8.5 w-auto max-w-32 pl-2.5 text-sm', value ? 'border-ink bg-sign-soft text-ink font-medium' : 'text-body')}>
      <option value="">{label}</option>
      {options.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
    </select>
  )
}

/** Nothing in this list, but the same search finds parcels in another one. */
function Elsewhere({ page, query }: { page: QueuePage; query: URLSearchParams }) {
  const wide = new URLSearchParams(query)
  for (const [k, v] of [['view', 'all'], ['scope', 'all'], ['per_page', '5'], ['page', '1']]) wide.set(k, v)
  const { data } = useQuery({ queryKey: ['queue', 'elsewhere', wide.toString()], queryFn: () => api<QueuePage>(`/ops/shipments?${wide}`), enabled: !page.elsewhere?.length })
  const found: { awb: string; source: Row['source']; name_masked?: string; city?: string }[] = page.elsewhere?.length ? page.elsewhere : (data?.rows ?? [])
  if (!found.length) return null
  return (
    <section aria-label="Found elsewhere" className="mx-auto -mt-6 max-w-md px-6 pb-14 text-center">
      <p className="text-ink font-medium">Found in {[...new Set(found.map((f) => ({ eval: 'evaluation', demo: 'demo', ops: 'pilot', replay: 'pilot' })[f.source]))].join(' and ')} shipments</p>
      <ul className="mt-2 space-y-1.5">{found.map((f) => <li key={f.awb}><Link to={`/shipments/${f.awb}`} className="border-line-2 hover:border-ink-3 flex flex-wrap items-center justify-between gap-x-3 rounded-md border px-3 py-2 text-left"><span className="text-ink font-mono text-sm">{f.awb}</span><span className="text-muted text-sm">{f.name_masked ? `${f.name_masked}, ${f.city}` : SOURCE[f.source]}</span></Link></li>)}</ul>
      {!!data && data.total > found.length && <Link to={`/queue?${new URLSearchParams({ view: 'all', scope: 'all', q: query.get('q') ?? '' })}`} className="text-ink mt-3 inline-block text-sm font-medium underline">All {num(data.total)}</Link>}
    </section>
  )
}

export function Queue() {
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const came = useLocation().state as { peeked?: boolean } | null
  const get = (k: string, fallback = '') => params.get(k) ?? fallback
  const me = useSession().data?.name
  const [more, setMore] = useState(false)
  const page = Number(get('page', '1')) || 1
  const [text, setText] = useState(get('q'))
  const [picked, setPicked] = useState<Record<string, Row>>({})

  // The address decides what is listed. When it changes, from here or the sidebar, the search box follows
  // and the selection is dropped, so an action never reaches rows from another list.
  const q = get('q')
  const list = ['view', 'scope', 'reason', 'language', 'brand', 'state', 'replied', 'owner', 'q'].map((k) => get(k)).join('|')
  const [shown, setShown] = useState({ q, list })
  if (shown.list !== list) {
    setShown({ q, list })
    setPicked({})
    // A phone number is never in the address, so a new list drops it, except when it just replaced another search.
    if (isNumber(text) ? shown.q === q : shown.q !== q) setText(q)
  }
  useEffect(() => queuePlace.set(params.toString()), [params])
  // The open inspection panel is part of the address, but not of what is listed.
  const open = params.get('peek')
  const query = new URLSearchParams(params)
  query.delete('peek')
  // Coming back from a shipment, the list is where it was left.
  const spot = query.toString()
  useEffect(() => {
    const keep = () => sessionStorage.setItem('queue-scroll', JSON.stringify([spot, window.scrollY]))
    window.addEventListener('scrollend', keep)
    return () => window.removeEventListener('scrollend', keep)
  }, [spot])

  const set = (changes: Record<string, string>) => {
    // Opening the panel is a step of its own, so Back closes it. Every other change replaces the address.
    const opens = !!changes.peek && !new URLSearchParams(window.location.search).has('peek')
    setParams(
      () => {
        // From the address, not the last render: two filters set quickly must both stay.
        const next = new URLSearchParams(window.location.search)
        if (!('page' in changes) && !('peek' in changes)) next.delete('page')
        if (!('peek' in changes)) next.delete('peek')
        for (const [k, v] of Object.entries(changes)) v ? next.set(k, v) : next.delete(k)
        return next
      },
      { replace: !opens, state: opens || (changes.peek && came?.peeked) ? { peeked: true } : null },
    )
  }

  useEffect(() => {
    const typed = isNumber(text) ? '' : text
    if (typed === get('q')) return
    const t = setTimeout(() => set({ q: typed }), 250)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text])

  const [asked, setAsked] = useState('')
  useEffect(() => { const t = setTimeout(() => setAsked(isNumber(text) ? text : ''), 250); return () => clearTimeout(t) }, [text])
  const number = isNumber(text)
  const caller = useCaller(number ? asked : '')
  const listed = useQuery({
    queryKey: ['queue', query.toString()],
    queryFn: () => api<QueuePage>(`/ops/shipments?${query}`),
    refetchInterval: 10_000,
    placeholderData: keepPreviousData,
  })
  // A caller's number is looked up in every list at once.
  const found = caller.data?.rows ?? []
  const data = number ? listed.data && { ...listed.data, rows: found, total: found.length, page: 1, per_page: 50, elsewhere: undefined } : listed.data
  const { isPlaceholderData, refetch } = listed
  const error = number ? caller.error : listed.error

  const view = get('view') || data?.view || ''
  // The first answer picks the view. After that it stays put, also when the last case in it is solved.
  const picks = !params.has('view') && !isPlaceholderData ? listed.data?.view : undefined
  useEffect(() => {
    if (picks) setParams((now) => { now.set('view', picks); return now }, { replace: true })
  }, [picks, setParams])

  const ready = !!data
  useEffect(() => {
    const [where, y] = JSON.parse(sessionStorage.getItem('queue-scroll') ?? '["",0]') as [string, number]
    if (ready && y && where === spot) window.scrollTo(0, y)
    // Only when the list first appears, not on every refresh.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready])

  const filters = ['reason', 'language', 'brand', 'state', 'replied', 'owner', 'q'].filter((k) => params.get(k))
  const clear = () => {
    setText('')
    set(Object.fromEntries(filters.map((f) => [f, ''])))
  }
  const filter = (name: string) => ({ value: get(name), onChange: (v: string) => set({ [name]: v }) })
  const pages = data ? Math.max(1, Math.ceil(data.total / data.per_page)) : 1

  const inside = filters.filter((k) => k !== 'q' && k !== 'owner')
  const named = (k: string) => { const v = get(k); return { reason: REASON[v], state: STEPS.find(([x]) => x === v)?.[1] ?? LINKED[v], language: LANG[v as Row['language']], brand: v, replied: v === 'true' ? 'Replied' : 'No reply yet' }[k] ?? v }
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
  const queries = useQueryClient()
  const toast = useToast()
  const place = `${(rows?.findIndex((r) => r.awb === open) ?? 0) + 1} of ${rows?.length ?? 0} on this page`
  const close = () => { const was = open; if (came?.peeked) navigate(-1); else set({ peek: '' }); if (was) setTimeout(() => document.getElementById(`row-${was}`)?.querySelector('a')?.focus()) }
  const step = (n: 1 | -1) => {
    // With the panel closed the focus walks down the list, so Enter opens the row and a screen reader names it.
    const from = open ?? (document.activeElement?.closest('tr')?.id ?? '').replace('row-', '')
    const at = rows?.findIndex((r) => r.awb === from) ?? -1
    const next = at < 0 ? rows?.[0] : rows?.[at + n]
    if (!next) return
    if (open) set({ peek: next.awb })
    const row = document.getElementById(`row-${next.awb}`)
    row?.scrollIntoView({ block: 'nearest' })
    if (!open) row?.querySelector('a')?.focus({ preventScroll: true })
  }
  const take = (awb: string) => {
    const r = rows?.find((x) => x.awb === awb)
    if (!r || r.takeover?.by === me) return
    if (r.done || r.state === 'OPTED_OUT') return toast('Nothing to take over here', 'info')
    if (r.takeover) return set({ peek: awb })  // the panel asks before it takes a case from a colleague
    api(`/ops/shipments/${awb}/takeover`, { method: 'POST', body: {} }).then(() => {
      toast('You have this conversation. The agent is paused.')
      queries.invalidateQueries({ queryKey: ['queue'] })
      queries.invalidateQueries({ queryKey: ['overview'] })
    }, (e: Error) => toast(e.message, 'error'))
  }
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const on = e.target as HTMLElement
      if (on.closest('input, textarea, select, dialog') || e.metaKey || e.ctrlKey || e.altKey) return
      const row = on.closest('tr')?.id.replace('row-', '')
      // Arrows still scroll the page and the panel's text. They move when a row or the panel itself has the focus.
      const arrows = row || on.matches('aside[data-peek]')
      const k = e.key.toLowerCase()
      if (k === 'j' || (e.key === 'ArrowDown' && arrows)) { e.preventDefault(); step(1) }
      else if (k === 'k' || (e.key === 'ArrowUp' && arrows)) { e.preventDefault(); step(-1) }
      else if (e.key === 'Escape' && open) close()
      else if (k === 't' && open) document.querySelector<HTMLButtonElement>('[data-peek] [data-takeover]')?.click()
      else if (k === 't' && row) take(row)
    }
    addEventListener('keydown', key)
    return () => removeEventListener('keydown', key)
  })
  const toggle = (awb: string) => (awb === open ? close() : set({ peek: awb }))
  const peek = (e: React.MouseEvent, awb: string) => { if (e.metaKey || e.ctrlKey || e.shiftKey || e.button) return; e.preventDefault(); toggle(awb) }
  // With the panel open there is less room, so the columns it repeats step aside.
  const aside = open ? 'hidden' : ''
  const lang = open ? 'hidden' : 'max-[90rem]:hidden'
  const wide = open ? 'hidden' : 'max-2xl:hidden'

  return (
    <div className={cx('bg-card min-h-dvh', open && 'xl:grid xl:grid-cols-[minmax(0,1fr)_26.5rem]')}>
      <div className="flex min-w-0 flex-col">
        <PageHead title="Queue"><ScopePicker value={get('scope', 'pilot') as Scope} onChange={(s) => set({ scope: s === 'pilot' ? '' : s })} /></PageHead>
        <div className="border-line border-b px-4 sm:px-6">
          <Tabs label="Queue views" value={view} onChange={(v) => set({ view: v })} items={[...VIEWS, ...EXTRA.filter((v) => v.key === view)].map((v) => ({ ...v, count: data?.counts[v.key], hot: ['desk', 'tms', 'disputed'].includes(v.key), apart: v.key === 'disputed' }))} />
        </div>
        <div className="border-line flex flex-wrap items-center gap-2 border-b px-4 py-2.5 sm:px-6">
          <div className="relative min-w-44 flex-1 max-sm:basis-full lg:max-w-46">
            <Search size={14} className="text-faint absolute top-2.5 left-2.5" aria-hidden="true" />
            <input type="search" aria-label="Search shipments" placeholder="AWB, phone, name" value={text} onChange={(e) => setText(e.target.value)} className="field h-8.5 pl-8 text-sm" />
          </div>
          <Pick {...filter('owner')} label="Owner" options={[['@me', 'Mine'], ['@none', 'Unowned'], ...(data?.owners ?? []).filter((n) => n !== me).map((n): [string, string] => [n, n])]} />
          <button type="button" aria-expanded={more} aria-controls="filters" onClick={() => setMore(!more)} className={cx('field text-ink inline-flex h-8.5 w-auto items-center gap-1.5 px-2.5 text-sm', !open && 'min-[90rem]:hidden')}><SlidersHorizontal size={14} aria-hidden="true" /> Filters{inside.length > 0 && ` ${inside.length}`}</button>
          <div id="filters" className={cx(more ? 'contents' : open ? 'hidden' : 'hidden min-[90rem]:contents')}>
            <Pick {...filter('reason')} label="Reason" options={Object.entries(REASON)} />
            <Pick {...filter('state')} label="Step" options={[...STEPS, ...(LINKED[get('state')] ? [[get('state'), LINKED[get('state')]] as [string, string]] : [])]} />
            <Pick {...filter('language')} label="Language" options={Object.entries(LANG)} />
            <Pick {...filter('brand')} label="Brand" options={(data?.brands ?? []).map((b) => [b, b])} />
            <Pick {...filter('replied')} label="Reply" options={[['true', 'Replied'], ['false', 'No reply yet']]} />
          </div>
          <div className={cx(more ? 'hidden' : open ? 'contents' : 'contents min-[90rem]:hidden')}>
            {inside.map((k) => <button key={k} type="button" aria-label={`Remove filter ${named(k)}`} onClick={() => set({ [k]: '' })} className="border-ink bg-sign-soft text-ink inline-flex h-8.5 items-center gap-1 rounded-md border px-2.5 text-sm font-medium">{named(k)} <X size={13} aria-hidden="true" /></button>)}
          </div>
          {filters.length > 0 && <Button variant="ghost" small onClick={clear}><X size={14} /> Clear {filters.length}</Button>}
          <select aria-label="Sort" className="field h-8.5 w-auto max-w-38 pl-2.5 text-sm sm:ml-auto" value={sort} onChange={(e) => set({ sort: e.target.value === 'priority' ? '' : e.target.value })}>
            <option value="priority">Highest priority</option>
            <option value="waiting">Customer waiting longest</option>
            <option value="failed_oldest">Oldest failure</option>
            <option value="failed_newest">Newest failure</option>
            <option value="activity">Latest activity</option>
            <option value="amount">Order value</option>
          </select>
        </div>

        {error && !data ? (
          <div className="p-6"><Failed error={error} retry={refetch} /></div>
        ) : !data ? (
          <div className="space-y-2 px-6 py-4">{Array.from({ length: 14 }, (_, i) => <Skeleton key={i} className="h-9" />)}</div>
        ) : !data.rows.length ? (
          number ? <Empty title={caller.error ? caller.error.message : caller.isFetching || asked !== text ? 'Searching…' : text.replace(/\D/g, '').length < 10 ? 'Type all 10 digits' : 'No shipment with this phone number'} action={<Button onClick={() => setText('')}>Clear</Button>}>The number is not kept in the address or in the browser.</Empty> : <>
          <Empty title={filters.length ? (data.counts.all && view !== 'all' ? 'None of the matches is in this view' : 'No shipments match these filters') : 'Nothing in this view'} action={filters.length > 0 && <span className="flex flex-wrap justify-center gap-2">{data.counts.all > 0 && view !== 'all' && <Button variant="primary" onClick={() => set({ view: 'all' })}>Show all {num(data.counts.all)}</Button>}<Button onClick={clear}>Clear filters</Button></span>} />
          {q && !data.counts.all && get('scope') !== 'all' && <Elsewhere page={data} query={query} />}
          </>
        ) : (
          <div className={cx('transition-opacity', isPlaceholderData && 'opacity-60')}>
            <table className="hidden w-full table-fixed text-left lg:table">
              <colgroup>
                <col className="w-11" /><col className={cx('w-18', !open && 'min-[90rem]:w-25')} /><col className="w-36" /><col /><col className={cx('w-29', aside)} /><col className={cx('w-20', lang)} /><col className={cx('w-29', wide)} /><col className="w-48" /><col className="w-20" /><col className="w-20" /><col className={cx('w-[17%]', aside)} />
              </colgroup>
              <thead className="bg-card text-muted sticky top-0 z-20 text-xs shadow-[inset_0_-1px_0_var(--color-line)]">
                <tr>
                  <th className="py-0 pl-6"><input type="checkbox" aria-label="Select every shipment on this page" className="accent-ink block size-3.5" checked={allHere} onChange={(e) => pick(data.rows, e.target.checked)} /></th>
                  <Head label="Priority" by="priority" sort={sort} set={set} />
                  <Head label="AWB" sort={sort} set={set} />
                  <Head label="Customer" sort={sort} set={set} />
                  <Head label="Why it failed" sort={sort} set={set} className={aside} />
                  <Head label="Language" sort={sort} set={set} className={lang} />
                  <Head label="Payment" by="amount" sort={sort} set={set} className={wide} />
                  <Head label="Status" sort={sort} set={set} />
                  <Head label="Customer waiting" by="waiting" sort={sort} set={set} />
                  <Head label="Failed" by="failed_oldest" sort={sort} set={set} />
                  <Head label="Next" sort={sort} set={set} className={cx('pr-6', aside)} />
                </tr>
              </thead>
              <tbody className="divide-line divide-y">
                {data.rows.map((r) => (
                  <tr key={r.awb} id={`row-${r.awb}`} onClick={(e) => !(e.target as HTMLElement).closest('a, button, input, label') && toggle(r.awb)} className={cx('h-10.5 cursor-pointer scroll-mt-10 [&>td]:truncate [&>td]:px-2', open === r.awb ? 'bg-sign-soft shadow-[inset_4px_0_0_var(--color-sign)]' : picked[r.awb] ? 'bg-canvas-2' : 'hover:bg-canvas')}>
                    <td className="!px-0"><label className="grid h-10 w-11 cursor-pointer place-items-center pl-3"><input type="checkbox" aria-label={`Select ${r.awb}`} className="accent-ink size-3.5" checked={!!picked[r.awb]} onChange={(e) => pick([r], e.target.checked)} /></label></td>
                    <td><Priority p={r.priority} bare={!!open} /></td>
                    <td><Link to={`/shipments/${r.awb}`} onClick={(e) => peek(e, r.awb)} className="text-ink font-mono text-sm hover:underline">{r.awb}</Link></td>
                    <td title={`${r.name_masked}, ${r.city} ${r.pincode}`}><span className="text-ink font-medium">{r.name_masked}</span> <span className="text-muted text-sm">{r.city}</span></td>
                    <td className={aside} title={r.remark}>{REASON[r.reason] ?? r.reason}</td>
                    <td className={lang}>{LANG[r.language]}</td>
                    <td className={wide}><span className="text-ink">{inr(r.amount)}</span> <span className="text-muted text-xs">{r.payment_mode === 'COD' ? 'COD' : 'online'}</span></td>
                    <td className="text-sm"><StateOf r={r} /></td>
                    <td className="text-warn text-sm font-medium" title={r.waiting_since ? `The customer wrote ${dateTime(r.waiting_since)}` : undefined}>{r.waiting_since && ago(r.waiting_since)}</td>
                    <td className="text-sm" title={r.attempted_at ? `Attempt ${r.attempt_no} failed ${dateTime(r.attempted_at)}` : undefined}>{ago(r.attempted_at)}</td>
                    <td className={cx('!pr-6 text-sm', aside, r.status === 'desk' || (r.done && r.dispute_open) ? 'text-ink font-medium' : r.status !== 'talking' && r.status !== 'changed' && 'text-muted')} title={[r.needs_human?.reason ?? r.next_action, r.desk_note && `${r.desk_note.by}: ${r.desk_note.text}`].filter(Boolean).join('. ')}>{r.hub_booking && r.status === 'booked' ? `Moved with the hub, ${slotText(r.hub_booking)}` : r.next_action}{r.desk_note && <span className="text-body block truncate text-xs font-normal">“{r.desk_note.text}”</span>}</td>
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
                      <span className="flex items-center justify-between gap-2"><span className="text-ink min-w-16 truncate font-medium">{r.name_masked}, {r.city}</span><span className="min-w-0 text-sm"><StateOf r={r} /></span></span>
                      <span className="mt-0.5 flex justify-between gap-3 text-sm"><span>{REASON[r.reason]} · {inr(r.amount)}</span>{r.waiting_since ? <span className="text-warn shrink-0 font-medium">Waiting {ago(r.waiting_since)}</span> : <span className="text-muted shrink-0">Failed {ago(r.attempted_at)} ago</span>}</span>
                      <span className="text-muted mt-0.5 flex justify-between text-xs"><span className="font-mono">{r.awb}</span>{!r.done && <span>Priority {r.priority.score}</span>}</span>
                      {(r.desk_note || r.call_again_at) && <span className="text-ink mt-1 block text-sm"><DeskNote r={r} /></span>}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        )}
        {data && data.total > 0 && (
          <footer className="border-line text-muted bg-card sticky bottom-0 z-10 mt-auto flex items-center justify-between gap-3 border-t px-4 py-2 text-sm sm:px-6">
            <span className="flex items-center gap-1.5">How priority works <Hint up>Points for recorded facts: waiting time, an unanswered message, a hand-over, order value. It predicts nothing. Open a row to see its points.</Hint><span className="ml-3 inline-flex items-center gap-1 max-xl:hidden"><Kbd>J</Kbd><Kbd>K</Kbd> move <Kbd>Enter</Kbd> open <Kbd>T</Kbd> take over</span></span>
            <span className="flex items-center gap-1">
              <span className="mr-2">{num((page - 1) * data.per_page + 1)}–{num(Math.min(page * data.per_page, data.total))} of {num(data.total)}</span>
              <Button small aria-label="Previous page" className="px-2" disabled={page <= 1} onClick={() => set({ page: String(page - 1) })}><ChevronLeft size={16} /></Button>
              <Button small aria-label="Next page" className="px-2" disabled={page >= pages} onClick={() => set({ page: String(page + 1) })}><ChevronRight size={16} /></Button>
            </span>
          </footer>
        )}
      </div>
      {open && <Peek awb={open} place={place} close={close} step={step} />}
      {chosen.length > 0 && <Selected rows={chosen} hidden={chosen.filter((r) => !here.has(r.awb)).length} clear={() => setPicked({})} />}
    </div>
  )
}
