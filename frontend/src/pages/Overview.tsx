import { ArrowRight, CircleCheck } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { api, useOverview, type Overview as Data, type QueuePage, type Scope } from '../api'
import { LANG, REASON, STATE, ago, inr, minutes, num } from '../labels'
import { Bar, Empty, Failed, PageHead, Section, Skeleton, Tag, cx } from '../ui'

export function ScopePicker({ value, onChange }: { value: Scope; onChange: (s: Scope) => void }) {
  return (
    <label className="text-muted flex items-center gap-2">
      Showing
      <select className="field w-auto" value={value} onChange={(e) => onChange(e.target.value as Scope)}>
        <option value="pilot">Pilot shipments</option>
        <option value="eval">Evaluation API traffic</option>
        <option value="demo">Public demo chats</option>
        <option value="all">Everything</option>
      </select>
    </label>
  )
}

/** The route a failed delivery takes back to the customer. Each stop is a recorded count. */
function Route({ d }: { d: Data }) {
  const share = (n: number, of: number, what: string) => (of ? `${Math.round((1000 * n) / of) / 10}% of ${what}` : '')
  const stops = [
    { label: 'Failed deliveries', value: d.total, note: `${num(d.open)} still open`, to: '/queue?view=all' },
    { label: 'Contacted', value: d.contacted, note: share(d.contacted, d.total, 'failed'), to: '/queue?view=all' },
    { label: 'Customer replied', value: d.replied, note: share(d.replied, d.contacted, 'contacted'), to: '/queue?view=all&replied=true' },
    { label: 'Issue resolved', value: d.fixed, note: d.replied ? `${share(d.fixed, d.replied, 'replied')}. Change accepted by the TMS` : 'Change accepted by the TMS', to: '/queue?view=resolved' },
    { label: 'Re-attempt scheduled', value: d.reattempts_booked, note: 'Has a day and slot, not delivered yet', to: '/queue?view=resolved' },
    { label: 'Delivered', value: d.delivered, note: d.delivery_known ? 'Reported by the TMS' : 'The TMS has not reported any', to: '/queue?view=all' },
  ]
  return (
    <section aria-label="Rescue route" className="bg-ink rounded-lg px-5 py-5 text-white">
      <h2 className="text-[0.9375rem] font-semibold">Rescue route</h2>
      <ol className="mt-3">
        {stops.map((s, i) => {
          const last = i === stops.length - 1
          return (
            <li key={s.label} className="relative">
              {!last && <span aria-hidden="true" className={cx('absolute top-6 left-[5px] h-full w-0.5', stops[i + 1].value > 0 ? 'bg-white/45' : 'bg-[repeating-linear-gradient(180deg,rgb(255_255_255/.4)_0_4px,transparent_4px_9px)]')} />}
              <Link to={s.to} className="group grid grid-cols-[12px_minmax(0,1fr)_auto] items-baseline gap-3 py-2">
                <span aria-hidden="true" className={cx('relative z-10 size-3 translate-y-px rounded-full border-2', s.value > 0 ? (i >= 3 ? 'border-teal-bright bg-teal-bright' : 'border-white bg-white') : 'bg-ink border-white/50')} />
                <span className="min-w-0"><span className="block font-medium group-hover:underline">{s.label}</span><span className="block text-xs text-white/70">{s.note}</span></span>
                <span className="text-lg leading-none font-semibold">{num(s.value)}</span>
              </Link>
            </li>
          )
        })}
      </ol>
      <Link to="/queue?view=returned" className="mt-2 flex items-baseline justify-between gap-3 border-t border-white/15 pt-3 hover:underline"><span>Returns the customer confirmed</span><span className="text-lg leading-none font-semibold">{num(d.rto_confirmed)}</span></Link>
    </section>
  )
}

/** What an operator should look at first. Every cell opens the matching queue. */
function Attention({ d, scope }: { d: Data; scope: Scope }) {
  const s = scope === 'pilot' ? '' : `&scope=${scope}`
  const cells = [
    { label: 'Need the desk', value: d.needs_human, note: `${num(d.needs_human_after_reply)} after the customer wrote`, to: `/queue?view=desk${s}`, hot: d.needs_human > 0 },
    { label: 'TMS changes unconfirmed', value: d.pending_tms, note: d.pending_tms ? 'Retrying with the same key' : 'Every change has an answer', to: `/queue?view=tms${s}`, hot: d.pending_tms > 0 },
    { label: 'With the agent', value: d.waiting_reply, note: 'One reminder, then the desk', to: `/queue?view=waiting${s}` },
    { label: 'Not contacted yet', value: d.not_contacted, note: d.median_first_contact_min === null ? 'No first messages sent yet' : `First message after ${minutes(d.median_first_contact_min).toLowerCase()} (median)`, to: `/queue?view=open&state=NEW${s}` },
  ]
  return (
    <div className="border-line bg-line grid grid-cols-2 gap-px overflow-hidden rounded-lg border lg:grid-cols-4">
      {cells.map((c) => (
        <Link key={c.label} to={c.to} className="bg-card hover:bg-paper group px-4 py-3.5 -outline-offset-2 sm:px-5">
          <span className="flex items-center justify-between"><span className="text-ink font-medium">{c.label}</span><ArrowRight size={14} className="text-faint opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100" /></span>
          <span className={cx('mt-1 block text-[1.625rem] leading-tight font-semibold tracking-[-0.01em]', c.hot ? 'text-amber' : 'text-ink')}>{num(c.value)}</span>
          <span className="text-muted block text-xs">{c.note}</span>
        </Link>
      ))}
    </div>
  )
}

function DeskList({ scope }: { scope: Scope }) {
  const { data, isPending, error, refetch } = useQuery({
    queryKey: ['queue', 'desk-top', scope],
    queryFn: () => api<QueuePage>(`/ops/shipments?view=desk&per_page=8&scope=${scope}`),
    refetchInterval: 10_000,
  })
  if (error) return <Failed error={error} retry={refetch} />
  if (isPending) return <Skeleton className="h-64" />
  if (!data.rows.length)
    return (
      <div className="flex items-center gap-2.5 py-3">
        <CircleCheck className="text-teal shrink-0" size={18} />
        <span>Nobody is waiting for the desk. Conversations land here when the agent hands one over.</span>
      </div>
    )
  return (
    <>
      <ul className="divide-line divide-y">
        {data.rows.map((r) => (
          <li key={r.awb}>
            <Link to={`/shipments/${r.awb}`} className="hover:bg-paper -mx-2 grid grid-cols-[1fr_auto] items-center gap-x-4 rounded px-2 py-2.5">
              <span className="min-w-0">
                <span className="text-ink block truncate font-medium">{r.needs_human?.reason ?? `With ${r.takeover?.by}`}</span>
                <span className="text-muted block truncate text-[0.8125rem]">
                  {r.name_masked}, {r.city} · {r.brand} · {inr(r.amount)}{r.priority.reasons.find((x) => x.text !== r.needs_human?.reason) && ` · ${r.priority.reasons.find((x) => x.text !== r.needs_human?.reason)!.text}`}
                </span>
              </span>
              <span className="text-right">
                <span className="text-ink block text-[0.8125rem] font-medium">{r.needs_human?.action ?? r.next_action}</span>
                <span className="text-faint block text-xs">waiting {ago(r.needs_human?.at ?? r.takeover?.at ?? null)}</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
      {data.total > data.rows.length && (
        <Link to="/queue?view=desk" className="text-teal mt-2 inline-flex items-center gap-1 font-medium hover:underline">
          See all {num(data.total)} <ArrowRight size={14} />
        </Link>
      )}
    </>
  )
}

function Latest({ scope }: { scope: Scope }) {
  const { data } = useQuery({
    queryKey: ['queue', 'latest', scope],
    queryFn: () => api<QueuePage>(`/ops/shipments?view=all&replied=true&sort=activity&per_page=6&scope=${scope}`),
    refetchInterval: 10_000,
  })
  if (!data) return <Skeleton className="h-64" />
  if (!data.rows.length) return <p className="text-muted py-6">No customer has replied yet. </p>
  return (
    <ul className="divide-line divide-y">
      {data.rows.map((r) => (
        <li key={r.awb}>
          <Link to={`/shipments/${r.awb}`} className="hover:bg-paper -mx-2 grid grid-cols-[1fr_auto] items-center gap-x-4 rounded px-2 py-2.5 sm:grid-cols-[1fr_9.5rem_4.5rem]">
            <span className="min-w-0">
              <span className="text-ink block truncate font-medium">{r.name_masked}, {r.city}</span>
              <span className="text-muted block truncate text-[0.8125rem]">{REASON[r.reason]} · {r.brand} · {LANG[r.language]}</span>
            </span>
            <span><StateTag state={r.state} takeover={r.takeover} /></span>
            <span className="text-faint text-right text-xs max-sm:hidden">{ago(r.last_customer_at)}</span>
          </Link>
        </li>
      ))}
    </ul>
  )
}

export function Overview() {
  const [scope, setScope] = useState<Scope>('pilot')
  const { data: d, error, isPending, refetch } = useOverview(scope)
  const head = (
    <PageHead title="Overview" sub={d && d.total > 0 ? `${num(d.open)} of ${num(d.total)} failed deliveries still open` : undefined}>
      <ScopePicker value={scope} onChange={setScope} />
    </PageHead>
  )
  if (error && !d) return <>{head}<Failed error={error} retry={refetch} /></>
  if (isPending)
    return (
      <>
        {head}
        <Skeleton className="h-24" />
        <div className="mt-5 grid gap-5 lg:grid-cols-[minmax(0,1fr)_22rem]"><Skeleton className="h-80" /><Skeleton className="h-80" /></div>
      </>
    )
  if (!d.total)
    return (
      <>
        {head}
        <Section title="No shipments yet">
          <Empty title={{ eval: 'No evaluation conversations yet', demo: 'No demo chats yet' }[scope as string] ?? 'Waiting for the first NDRs'}>
            {scope === 'eval' ? 'Conversations started through the evaluation API appear here.' : scope === 'demo' ? 'Chats started from the public demo page appear here.' : 'NDRs appear here as soon as they are read from the TMS. Check the sync status in the sidebar.'}
          </Empty>
        </Section>
      </>
    )

  const maxReason = Math.max(...d.by_reason.map((r) => r.total))
  return (
    <>
      {head}
      <Attention d={d} scope={scope} />
      <div className="mt-5 grid min-w-0 items-start gap-5 [&>*]:min-w-0 lg:grid-cols-[minmax(0,1fr)_19rem] xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="grid min-w-0 gap-5 [&>*]:min-w-0">
          <Section title="Needs the desk now" note="Most urgent first"><DeskList scope={scope} /></Section>
          <Section title="Latest replies"><Latest scope={scope} /></Section>
        </div>
        <div className="grid min-w-0 gap-5 [&>*]:min-w-0">
          <Route d={d} />
          <Section title="Why deliveries failed">
            <ul className="space-y-2.5">
              {d.by_reason.map((r) => (
                <li key={r.key}>
                  <Link to={`/queue?view=all&reason=${r.key}`} className="group block">
                    <span className="mb-1 flex justify-between">
                      <span className="text-ink group-hover:underline">{REASON[r.key] ?? r.key}</span>
                      <span>{num(r.total)} <span className="text-faint">({Math.round((100 * r.total) / d.total)}%)</span></span>
                    </span>
                    <Bar value={r.total} max={maxReason} />
                  </Link>
                </li>
              ))}
            </ul>
          </Section>
        </div>
      </div>
      {d.replayed > 0 && (
        <p className="text-muted mt-4 text-[0.8125rem]">Demo data: on {num(d.replayed)} of these shipments the customer's side was replayed from the pilot pack's sample conversations. The agent and the TMS writes are real.</p>
      )}
    </>
  )
}

export const StateTag = ({ state, takeover }: { state: string; takeover?: { by: string } | null }) => {
  const s = STATE[state] ?? { label: state, tone: 'neutral' as const }
  return <Tag tone={s.tone}>{takeover ? `With ${takeover.by}` : s.label}</Tag>
}
