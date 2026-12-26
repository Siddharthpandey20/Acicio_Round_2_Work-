import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ChevronDown, ChevronLeft, ChevronRight, MessageCircle, Search, X } from 'lucide-react'
import { Fragment, useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { api, type QueuePage, type Row, type Scope } from '../api'
import { LANG, REASON, STATE, ago, inr, num } from '../labels'
import { Button, Empty, Failed, PageHead, Skeleton, Tabs, cx } from '../ui'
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

const LEVEL = { high: 'bg-red', medium: 'bg-amber-mark', low: 'bg-line-2', none: 'bg-transparent' }

function Priority({ p, open, toggle }: { p: Row['priority']; open: boolean; toggle: () => void }) {
  if (p.level === 'none') return <span className="text-faint">Done</span>
  return (
    <button type="button" aria-expanded={open} onClick={toggle} className="group flex w-full items-stretch gap-2.5 text-left">
      <span className={cx('w-1 shrink-0 rounded-full', LEVEL[p.level])} aria-hidden="true" />
      <span className="min-w-0">
        <span className="text-ink flex items-center gap-1 font-medium capitalize">{p.level} <span className="text-muted font-normal">{p.score}</span><ChevronDown size={13} className={cx('text-faint transition-transform', open && 'rotate-180')} aria-hidden="true" /></span>
        <span className="text-muted block text-xs group-hover:underline">{p.reasons[0]?.text ?? 'Nothing pressing'}</span>
      </span>
    </button>
  )
}

const Why = ({ p }: { p: Row['priority'] }) => (
  <ul className="max-w-md space-y-0.5 text-[0.8125rem]">
    {p.reasons.map((r) => <li key={r.text} className="flex justify-between gap-6"><span>{r.text}</span><span className="text-muted">+{r.points}</span></li>)}
    <li className="border-line-2 text-ink flex justify-between gap-6 border-t pt-1 font-medium"><span>Priority score</span><span>{p.score}</span></li>
  </ul>
)

export function Queue() {
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const get = (k: string, fallback = '') => params.get(k) ?? fallback
  const view = get('view', 'open')
  const page = Number(get('page', '1')) || 1
  const [text, setText] = useState(get('q'))
  const [why, setWhy] = useState<string | null>(null)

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

  const filters = ['reason', 'language', 'brand', 'state', 'replied', 'q'].filter((k) => params.get(k))
  const clear = () => {
    setText('')
    set(Object.fromEntries(filters.map((f) => [f, ''])))
  }
  const Pick = ({ name, label, options }: { name: string; label: string; options: [string, string][] }) => (
    <select aria-label={label} value={get(name)} onChange={(e) => set({ [name]: e.target.value })} className={cx('field pr-1 pl-2 sm:w-auto sm:max-w-34', get(name) && 'border-ink-3 font-medium')}>
      <option value="">{label}</option>
      {options.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
    </select>
  )
  const pages = data ? Math.max(1, Math.ceil(data.total / data.per_page)) : 1

  return (
    <>
      <PageHead title="NDR queue" sub="Most urgent first.">
        <ScopePicker value={get('scope', 'pilot') as Scope} onChange={(s) => set({ scope: s === 'pilot' ? '' : s })} />
      </PageHead>

      <div className="border-line bg-card rounded-lg border">
        <div className="border-line border-b px-2">
          <Tabs label="Queue views" value={view} onChange={(v) => set({ view: v })} items={VIEWS.map((v) => ({ ...v, count: data?.counts[v.key] }))} />
        </div>
        <div className="border-line grid grid-cols-2 items-center gap-2 border-b p-3 sm:flex sm:flex-wrap">
          <div className="relative col-span-2 min-w-40 flex-1 lg:max-w-64">
            <Search size={15} className="text-faint absolute top-2.5 left-2.5" aria-hidden="true" />
            <input type="search" aria-label="Search shipments" placeholder="AWB, name, city, pincode" value={text} onChange={(e) => setText(e.target.value)} className="field pl-8" />
          </div>
          <Pick name="reason" label="Any reason" options={Object.entries(REASON)} />
          <Pick name="language" label="Any language" options={Object.entries(LANG)} />
          <Pick name="state" label="Any state" options={Object.entries(STATE).map(([k, v]) => [k, v.label])} />
          <Pick name="brand" label="Any brand" options={(data?.brands ?? []).map((b) => [b, b])} />
          <Pick name="replied" label="Replied or not" options={[['true', 'Customer replied'], ['false', 'No reply yet']]} />
          {filters.length > 0 && <Button variant="ghost" onClick={clear}><X size={14} /> Clear</Button>}
          <label className="text-muted col-span-2 flex items-center gap-2 sm:ml-auto">
            <span className="sr-only">Sort</span>
            <select className="field w-44" value={get('sort', 'priority')} onChange={(e) => set({ sort: e.target.value })}>
              <option value="priority">Sort: priority</option>
              <option value="failed_oldest">Sort: oldest failure</option>
              <option value="failed_newest">Sort: newest failure</option>
              <option value="activity">Sort: latest activity</option>
              <option value="amount">Sort: order value</option>
            </select>
          </label>
        </div>

        {error && !data ? (
          <div className="p-4"><Failed error={error} retry={refetch} /></div>
        ) : isPending ? (
          <div className="space-y-2 p-4">{Array.from({ length: 10 }, (_, i) => <Skeleton key={i} className="h-10" />)}</div>
        ) : !data.rows.length ? (
          <Empty title={filters.length ? 'No shipments match these filters' : 'Nothing in this view'} action={filters.length > 0 && <Button onClick={clear}>Clear filters</Button>}>
            {view === 'desk' && !filters.length && 'Conversations appear here when the agent hands one over.'}
          </Empty>
        ) : (
          <div className={cx('transition-opacity', isPlaceholderData && 'opacity-60')}>
            {/* Wide screens: table */}
            <div className="hidden overflow-x-auto xl:block">
              <table className="w-full text-left">
                <thead className="text-faint text-xs">
                  <tr className="border-line border-b">
                    {['Priority', 'Shipment', 'Customer', 'Why it failed', 'State and next action', 'Since failure'].map((h) => (
                      <th key={h} scope="col" className="px-3 py-2 font-medium whitespace-nowrap first:pl-5 last:pr-5 last:text-right">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-line divide-y">
                  {data.rows.map((r) => (
                    <Fragment key={r.awb}>
                    <tr onClick={(e) => !(e.target as HTMLElement).closest('a, button') && navigate(`/shipments/${r.awb}`)} className="hover:bg-paper cursor-pointer align-top">
                      <td className="w-56 min-w-44 py-2.5 pr-3 pl-5"><Priority p={r.priority} open={why === r.awb} toggle={() => setWhy(why === r.awb ? null : r.awb)} /></td>
                      <td className="px-3 py-2.5">
                        <Link to={`/shipments/${r.awb}`} className="text-ink font-mono text-[0.8125rem] font-medium whitespace-nowrap hover:underline">{r.awb}</Link>
                        <span className="text-muted block text-xs whitespace-nowrap">{r.brand} · {r.payment_mode === 'COD' ? 'COD' : 'Prepaid'} {inr(r.amount)}</span>
                      </td>
                      <td className="px-3 py-2.5 whitespace-nowrap">
                        <span className="text-ink flex items-center gap-1.5">
                          {r.name_masked}
                          {r.unread > 0 && !r.done && <MessageCircle size={13} className="text-amber" aria-label={`${r.unread} unanswered`} />}
                        </span>
                        <span className="text-muted block text-xs">{r.city} {r.pincode} · {LANG[r.language]}</span>
                      </td>
                      <td className="px-3 py-2.5"><span className="whitespace-nowrap">{REASON[r.reason] ?? r.reason}</span><span className="text-muted block max-w-44 truncate text-xs" title={r.remark}>{r.remark}</span></td>
                      <td className="px-3 py-2.5"><StateTag state={r.state} takeover={r.takeover} /><span className="text-ink mt-1 block min-w-36 text-xs">{r.next_action}</span></td>
                      <td className="py-2.5 pr-5 pl-3 text-right whitespace-nowrap">{ago(r.attempted_at)}<span className="text-muted block text-xs">attempt {r.attempt_no}</span></td>
                    </tr>
                    {why === r.awb && <tr className="bg-paper"><td colSpan={6} className="py-3 pr-5 pl-[2.1rem]"><Why p={r.priority} /></td></tr>}
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>
            {/* Phones: list */}
            <ul className="divide-line divide-y xl:hidden">
              {data.rows.map((r) => (
                <li key={r.awb}>
                  <Link to={`/shipments/${r.awb}`} className="block px-4 py-3">
                    <span className="flex items-center justify-between gap-2"><span className="text-ink font-medium">{r.name_masked}, {r.city}</span><StateTag state={r.state} takeover={r.takeover} /></span>
                    <span className="mt-1 flex justify-between"><span>{REASON[r.reason]}</span><span className="text-muted">{ago(r.attempted_at)}</span></span>
                    <span className="text-muted mt-0.5 block font-mono text-xs">{r.awb}</span>
                  </Link>
                  <div className="px-4 pb-3"><Priority p={r.priority} open={why === r.awb} toggle={() => setWhy(why === r.awb ? null : r.awb)} />{why === r.awb && <div className="mt-2"><Why p={r.priority} /></div>}</div>
                </li>
              ))}
            </ul>
          </div>
        )}
        {data && data.total > 0 && (
          <footer className="border-line text-muted flex items-center justify-between border-t px-4 py-2.5">
            <span>{num((page - 1) * data.per_page + 1)} to {num(Math.min(page * data.per_page, data.total))} of {num(data.total)}</span>
            <span className="flex items-center gap-1">
              <Button aria-label="Previous page" className="px-2" disabled={page <= 1} onClick={() => set({ page: String(page - 1) })}><ChevronLeft size={16} /></Button>
              <Button aria-label="Next page" className="px-2" disabled={page >= pages} onClick={() => set({ page: String(page + 1) })}><ChevronRight size={16} /></Button>
            </span>
          </footer>
        )}
      </div>
      <p className="text-muted mt-3 text-[0.8125rem]">Priority adds up points for recorded facts, and predicts nothing. Open one to see its points. High starts at 60, medium at 30.</p>
    </>
  )
}
