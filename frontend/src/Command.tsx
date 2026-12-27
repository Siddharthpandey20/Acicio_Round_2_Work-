import { useQuery } from '@tanstack/react-query'
import { CornerDownLeft, Package, Search } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { api, isNumber, useCaller, type QueuePage } from './api'
import { REASON } from './labels'
import { SOURCE, StateOf } from './parts'
import { Kbd, Tag, cx } from './ui'

const GO: { label: string; hint: string; to: string }[] = [
  { label: 'Overview', hint: 'Page', to: '/overview' },
  { label: 'Queue', hint: 'Page', to: '/queue' },
  { label: 'Cases that need the desk', hint: 'Queue', to: '/queue?view=desk' },
  { label: 'Longest waiting', hint: 'Queue', to: '/queue?sort=failed_oldest' },
  { label: 'Customers who replied', hint: 'Queue', to: '/queue?view=all&replied=true&sort=activity' },
  { label: 'TMS changes not confirmed', hint: 'Queue', to: '/queue?view=tms' },
  { label: 'Disputed attempts', hint: 'Queue', to: '/queue?view=disputed' },
  { label: 'Recovery Intelligence', hint: 'Page', to: '/intelligence' },
  { label: 'Analytics', hint: 'Page', to: '/analytics' },
  { label: 'Agent Lab', hint: 'Page', to: '/lab' },
  { label: 'Compare agent versions', hint: 'Agent Lab', to: '/lab?tab=compare' },
  { label: 'Incident drill', hint: 'Agent Lab', to: '/lab?tab=drill' },
  { label: 'Try a conversation', hint: 'Agent Lab', to: '/lab?tab=try' },
  { label: 'Playbooks', hint: 'Page', to: '/playbooks' },
  { label: 'Emergency stop', hint: 'FDE Studio', to: '/studio#rollout' },
  { label: 'Rollout', hint: 'FDE Studio', to: '/studio' },
  { label: 'Readiness report', hint: 'FDE Studio', to: '/studio/report' },
]

/** Find a shipment or go to any page. Opens with "/" or Ctrl K. */
export function Command({ onClose }: { onClose: () => void }) {
  const box = useRef<HTMLDialogElement>(null)
  const navigate = useNavigate()
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [at, setAt] = useState(0)
  useEffect(() => box.current?.showModal(), [])
  useEffect(() => { const t = setTimeout(() => setQ(text.trim()), 180); return () => clearTimeout(t) }, [text])
  // A caller's number goes to its own search. Every other text searches all lists, demo and evaluation too.
  const number = isNumber(q)
  const caller = useCaller(q)
  const typed = useQuery({ queryKey: ['find', q], queryFn: () => api<QueuePage>(`/ops/shipments?${new URLSearchParams({ view: 'all', scope: 'all', per_page: '6', q })}`), enabled: q.length > 1 && !number })
  const data = number ? undefined : typed.data
  const found = number ? (caller.data?.rows ?? []) : q.length > 1 ? (data?.rows ?? []).slice(0, 6) : []
  const pages = GO.filter((g) => `${g.label} ${g.hint}`.toLowerCase().includes(text.trim().toLowerCase())).slice(0, text ? 5 : 17)
  const items = [
    ...found.map((r) => ({ key: r.awb, to: `/shipments/${r.awb}`, body: <><Package size={15} className="text-muted shrink-0" aria-hidden="true" /><span className="text-ink font-mono text-sm">{r.awb}</span><span className="text-muted min-w-0 flex-1 truncate text-sm">{r.name_masked}, {r.city} · {REASON[r.reason]}</span>{(r.source === 'eval' || r.source === 'demo') && <Tag>{SOURCE[r.source]}</Tag>}<span className="text-sm max-sm:hidden"><StateOf r={r} /></span></> })),
    ...(found.length && data && data.total > found.length ? [{ key: 'all', to: `/queue?${new URLSearchParams({ view: 'all', scope: 'all', q })}`, body: <span className="text-ink">All {data.total.toLocaleString('en-IN')} matching shipments</span> }] : []),
    ...pages.map((g) => ({ key: g.to, to: g.to, body: <><span className="text-ink flex-1">{g.label}</span><span className="text-muted text-sm">{g.hint}</span></> })),
  ]
  const now = Math.min(at, Math.max(0, items.length - 1))
  const go = (to: string) => { box.current?.close(); navigate(to) }
  return (
    <dialog ref={box} onClose={onClose} onClick={(e) => e.target === box.current && box.current?.close()} aria-label="Find or go to" className="rise bg-card text-body mx-auto mt-[12vh] mb-0 w-[min(38rem,calc(100vw-1.5rem))] rounded-xl p-0 shadow-(--shadow-pop) backdrop:bg-ink/45">
      <div className="border-line flex items-center gap-2.5 border-b px-4">
        <Search size={17} className="text-muted shrink-0" aria-hidden="true" />
        <input
          autoFocus role="combobox" aria-expanded="true" aria-controls="found" aria-activedescendant={items[now] && `f-${now}`} aria-label="AWB, phone, city or page" placeholder="AWB, phone, customer, city or page" value={text}
          onChange={(e) => { setText(e.target.value); setAt(0) }} className="text-ink placeholder:text-faint h-13 w-full bg-transparent text-lg outline-none"
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); setAt((now + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length) }
            if (e.key === 'Enter' && items[now]) { e.preventDefault(); go(items[now].to) }
          }}
        />
        <Kbd>Esc</Kbd>
      </div>
      <ul id="found" role="listbox" aria-label="Results" className="max-h-[52vh] overflow-y-auto p-1.5">
        {items.map((x, i) => (
          <li key={x.key} id={`f-${i}`} role="option" aria-selected={i === now} ref={(el) => { if (i === now) el?.scrollIntoView({ block: 'nearest' }) }} onMouseMove={() => i !== at && setAt(i)} onClick={() => go(x.to)} className={cx('flex h-10 cursor-pointer items-center gap-2.5 rounded-md px-3', i === now && 'bg-canvas-2')}>
            {x.body}{i === now && <CornerDownLeft size={14} className="text-muted shrink-0" aria-hidden="true" />}
          </li>
        ))}
        {!items.length && <li className="text-muted px-3 py-6 text-center">{q !== text.trim() || typed.isFetching || caller.isFetching ? 'Searching…' : caller.error?.message ?? (number && q.replace(/\D/g, '').length < 10 ? 'Type all 10 digits of the phone number.' : 'Nothing matches.')}</li>}
      </ul>
    </dialog>
  )
}
