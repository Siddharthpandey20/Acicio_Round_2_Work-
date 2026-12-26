import { ArrowRight, CircleCheck, Undo2 } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { api, useOverview, useSession, type Overview as Data, type QueuePage, type Scope } from '../api'
import { LANG, REASON, SLOT, STATE, ago, dateTime, day, inr, minutes, num, since } from '../labels'
import { Bar, Empty, Failed, PageHead, Section, Skeleton, Tag, cx } from '../ui'

export function ScopePicker({ value, onChange }: { value: Scope; onChange: (s: Scope) => void }) {
  return (
    <label className="text-muted flex items-center gap-2 text-[0.8125rem]">
      Showing
      <select className="field h-8.5 w-auto text-[0.8125rem]" value={value} onChange={(e) => onChange(e.target.value as Scope)}>
        <option value="pilot">Pilot shipments</option>
        <option value="eval">Evaluation API traffic</option>
        <option value="demo">Public demo chats</option>
        <option value="all">Everything</option>
      </select>
    </label>
  )
}

/** The four numbers the client asked for, each with what it divides by. */
function Headline({ d, scope }: { d: Data; scope: Scope }) {
  const s = scope === 'pilot' ? '' : `&scope=${scope}`
  const cards = [
    { label: 'Contacted', value: num(d.contacted), note: `of ${num(d.total)} failed deliveries got our first message`, to: `/queue?view=contacted${s}` },
    { label: 'Resolved', value: num(d.fixed), note: d.contacted ? `${d.fix_rate_of_contacted}% of contacted. The TMS accepted a new slot, address or payment` : 'Nobody contacted yet', to: `/queue?view=resolved${s}` },
    { label: 'Rescued', value: d.rescued_rate === null ? 'Not measurable yet' : `${d.rescued_rate}%`, note: d.rescued_rate === null ? 'Counts only parcels the TMS reports as delivered. It has reported none' : `${num(d.delivered)} of ${num(d.contacted)} contacted, reported delivered by the TMS`, to: `/queue?view=delivered${s}`, soft: d.rescued_rate === null },
    { label: 'Time to resolve', value: d.median_resolve_min === null ? 'None yet' : minutes(d.median_resolve_min), note: 'Median, from our first message to the TMS accepting the change', to: `/analytics` },
  ]
  return (
    <section aria-label="Main numbers" className="border-line border-b px-4 py-5 sm:px-6">
      <div className="divide-line grid gap-y-5 max-sm:divide-y sm:grid-cols-2 xl:grid-cols-4 xl:divide-x">
        {cards.map((c) => (
          <Link key={c.label} to={c.to} className="group block max-sm:pt-4 max-sm:first:pt-0 sm:pr-6 xl:pl-6 xl:first:pl-0">
            <span className="text-ink block font-medium group-hover:underline">{c.label}</span>
            <span className={cx('block leading-9 font-semibold tracking-[-0.02em]', c.soft ? 'text-muted text-lg' : 'text-ink text-[1.75rem]')}>{c.value}</span>
            <span className="text-muted block max-w-64 text-[0.8125rem]">{c.note}.</span>
          </Link>
        ))}
      </div>
      {d.since && <p className="text-muted mt-3 text-xs">Every shipment read since {dateTime(d.since)}.{d.replayed > 0 && ` Includes ${num(d.replayed)} shipments with invented customer replies (demo data).`}</p>}
    </section>
  )
}

/** The route a failed delivery takes back to the customer. Each stop is a recorded count, and the line is as heavy as its traffic. */
export function RouteLine({ d, scope }: { d: Data; scope: Scope }) {
  const s = scope === 'pilot' ? '' : `&scope=${scope}`
  const share = (n: number, of: number, what: string) => (of ? `${Math.round((1000 * n) / of) / 10}% of ${what}` : '')
  const stops = [
    { label: 'Failed', value: d.total, note: `${num(d.open)} still open`, to: `/queue?view=all${s}` },
    { label: 'Contacted', value: d.contacted, note: share(d.contacted, d.total, 'failed'), to: `/queue?view=contacted${s}` },
    { label: 'Replied', value: d.replied, note: share(d.replied, d.contacted, 'contacted'), to: `/queue?view=all&replied=true${s}` },
    { label: 'Resolved', value: d.fixed, note: `${share(d.fixed, d.replied, 'replied')}${d.replied ? ', ' : ''}TMS accepted`, to: `/queue?view=resolved${s}` },
    { label: 'Re-attempt booked', value: d.reattempts_booked, note: 'Has a day and slot', to: `/queue?view=booked${s}` },
    { label: 'Delivered', value: d.delivered, note: d.delivered ? 'Reported by the TMS' : 'None reported by the TMS', to: `/queue?view=delivered${s}` },
  ]
  const weight = (n: number) => 2 + Math.round(8 * Math.sqrt(d.total ? n / d.total : 0))
  return (
    <section aria-label="Rescue route" className="border-line border-b px-4 py-5 sm:px-6">
      <div className="grid gap-x-6 gap-y-4 lg:grid-cols-[minmax(0,1fr)_10.5rem]">
        <ol className="grid max-lg:gap-y-3 lg:grid-cols-6">
          {stops.map((x, i) => {
            const next = stops[i + 1]
            const settled = i >= 3
            return (
              <li key={x.label} className="relative min-w-0">
                <Link to={x.to} className="group grid max-lg:grid-cols-[1rem_minmax(0,1fr)_auto] max-lg:items-center max-lg:gap-x-3 lg:block lg:pr-3">
                  <span className="text-muted group-hover:text-ink block text-[0.8125rem] group-hover:underline max-lg:order-2">{x.label}</span>
                  <span className={cx('text-ink block text-[1.0625rem] leading-tight font-semibold tracking-[-0.02em] max-lg:order-3 max-lg:text-lg', settled && x.value > 0 && 'text-teal')}>{num(x.value)}</span>
                  <span aria-hidden="true" className="relative block max-lg:order-1 max-lg:size-3.5 lg:my-2 lg:-mr-3 lg:h-4">
                    {next && <span className={cx('absolute top-1/2 right-0 left-2 -translate-y-1/2 max-lg:hidden', next.value ? (settled || i === 2 ? 'bg-teal' : 'bg-ink') : 'bg-[repeating-linear-gradient(90deg,var(--color-line-2)_0_5px,transparent_5px_10px)]')} style={{ height: next.value ? weight(next.value) : 2 }} />}
                    <span className={cx('absolute top-1/2 left-0 z-10 size-3.5 -translate-y-1/2 rounded-full border-[3px]', !x.value ? 'border-line-2 bg-card' : settled ? 'border-teal bg-teal' : i ? 'border-ink bg-ink' : 'border-ink bg-card')} />
                  </span>
                  <span className="text-muted block text-xs max-lg:hidden">{x.note}</span>
                </Link>
              </li>
            )
          })}
        </ol>
        <Link to={`/queue?view=returned${s}`} className="group border-line max-lg:flex max-lg:items-center max-lg:justify-between max-lg:border-t max-lg:pt-3 lg:border-l lg:pl-5">
          <span className="text-muted group-hover:text-ink block text-[0.8125rem] group-hover:underline">Going back</span>
          <span className={cx('block text-[1.0625rem] leading-tight font-semibold tracking-[-0.02em] max-lg:text-lg', d.rto_confirmed ? 'text-red' : 'text-ink')}>{num(d.rto_confirmed)}</span>
          <span aria-hidden="true" className="my-2 flex h-4 items-center max-lg:hidden"><Undo2 size={16} className={d.rto_confirmed ? 'text-red' : 'text-line-2'} /></span>
          <span className="text-muted block text-xs max-lg:hidden">Return accepted by the TMS</span>
        </Link>
      </div>
    </section>
  )
}

/** What is moving right now. Every line opens the matching queue. */
function Now({ d, scope }: { d: Data; scope: Scope }) {
  const s = scope === 'pilot' ? '' : `&scope=${scope}`
  const rows = [
    { label: 'With the agent', value: d.waiting_reply, note: 'Waiting for the customer. One reminder, then the desk.', to: `/queue?view=waiting${s}` },
    { label: 'TMS changes unconfirmed', value: d.pending_tms, note: d.pending_tms ? 'Being retried with the same key' : 'Every change has an answer', to: `/queue?view=tms${s}`, hot: d.pending_tms > 0 },
    { label: 'Not contacted yet', value: d.not_contacted, note: d.median_first_contact_min === null ? 'No first messages sent yet' : `First message after ${minutes(d.median_first_contact_min).toLowerCase()} (median)`, to: `/queue?view=open&state=NEW${s}` },
    { label: 'Asked us to stop', value: d.opted_out, note: 'Never messaged again', to: `/queue?view=all&state=OPTED_OUT${s}` },
  ]
  return (
    <ul className="divide-line divide-y">
      {rows.map((r) => (
        <li key={r.label}><Link to={r.to} className="group grid grid-cols-[1fr_auto] gap-x-4 py-2.5 first:pt-0">
          <span className="text-ink group-hover:underline">{r.label}</span><span className={cx('text-right text-[0.9375rem] font-semibold', r.hot ? 'text-amber' : 'text-ink')}>{num(r.value)}</span>
          <span className="text-muted col-span-2 text-xs">{r.note}</span>
        </Link></li>
      ))}
    </ul>
  )
}

function DeskList({ scope }: { scope: Scope }) {
  const me = useSession().data?.name
  const { data, isPending, error, refetch } = useQuery({
    queryKey: ['queue', 'desk-top', scope],
    queryFn: () => api<QueuePage>(`/ops/shipments?view=desk&per_page=8&scope=${scope}`),
    refetchInterval: 10_000,
  })
  if (error) return <Failed error={error} retry={refetch} />
  if (isPending) return <Skeleton className="h-64" />
  if (!data.rows.length)
    return (
      <div className="border-line flex items-center gap-2.5 border-y py-4">
        <CircleCheck className="text-teal shrink-0" size={18} />
        <span>Nobody is waiting for the desk. Conversations land here when the agent hands one over.</span>
      </div>
    )
  return (
    <>
      <ul className="divide-line border-line divide-y border-y">
        {data.rows.map((r) => {
          const extra = r.priority.reasons.find((x) => x.text !== r.needs_human?.reason)
          return (
            <li key={r.awb}>
              <Link to={`/shipments/${r.awb}`} className="hover:bg-paper group -mx-2 grid grid-cols-[3px_minmax(0,1fr)_auto] items-center gap-x-3 rounded px-2 py-2.5">
                <span aria-hidden="true" className={cx('h-9 rounded-full', r.priority.level === 'high' ? 'bg-red' : 'bg-amber-mark')} />
                <span className="min-w-0">
                  <span className="text-ink block truncate font-medium">{r.takeover ? `With ${r.takeover.by === me ? 'you' : r.takeover.by}` : r.needs_human?.reason}</span>
                  <span className="text-muted block truncate text-[0.8125rem]">{r.name_masked}, {r.city} · {r.brand} · {r.payment_mode === 'COD' ? 'COD' : 'Prepaid'} {inr(r.amount)}{extra && ` · ${extra.text}`}</span>
                </span>
                <span className="text-right">
                  <span className="text-ink inline-flex items-center gap-1 text-[0.8125rem] font-medium group-hover:underline">{r.takeover && r.takeover.by !== me ? 'Open' : (r.needs_human?.action ?? r.next_action)} <ArrowRight size={13} className="text-muted" /></span>
                  <span className="text-muted block text-xs">{since(r.takeover?.at ?? r.needs_human?.at ?? null)}</span>
                </span>
              </Link>
            </li>
          )
        })}
      </ul>
      {data.total > data.rows.length && (
        <Link to={`/queue?view=desk${scope === 'pilot' ? '' : `&scope=${scope}`}`} className="text-teal mt-2 inline-flex items-center gap-1 font-medium hover:underline">
          See all {num(data.total)} <ArrowRight size={14} />
        </Link>
      )}
    </>
  )
}

function Latest({ scope }: { scope: Scope }) {
  const { data } = useQuery({
    queryKey: ['queue', 'latest', scope],
    queryFn: () => api<QueuePage>(`/ops/shipments?view=all&replied=true&sort=activity&per_page=8&scope=${scope}`),
    refetchInterval: 10_000,
  })
  if (!data) return <Skeleton className="h-64" />
  if (!data.rows.length) return <p className="text-muted py-6">No customer has replied yet. </p>
  return (
    <ul className="divide-line border-line divide-y border-y">
      {data.rows.map((r) => (
        <li key={r.awb}>
          <Link to={`/shipments/${r.awb}`} className="hover:bg-paper -mx-2 grid grid-cols-[1fr_auto] items-center gap-x-4 rounded px-2 py-2.5 sm:grid-cols-[minmax(0,1fr)_8.5rem_4.5rem] md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_8.5rem_4.5rem]">
            <span className="min-w-0">
              <span className="text-ink block truncate font-medium">{r.name_masked}, {r.city}</span>
              <span className="text-muted block truncate text-[0.8125rem]">{REASON[r.reason]} · {LANG[r.language]}</span>
            </span>
            <span className="text-body truncate text-[0.8125rem] max-md:hidden">{r.booking ? `Booked ${day(r.booking.date)}, ${SLOT[r.booking.slot].toLowerCase()}` : r.next_action}</span>
            <span><StateTag state={r.state} takeover={r.takeover} desk={!!r.needs_human} /></span>
            <span className="text-muted text-right text-xs max-sm:hidden">{ago(r.last_customer_at)}</span>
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
  if (error && !d) return <>{head}<div className="p-6"><Failed error={error} retry={refetch} /></div></>
  if (isPending)
    return (
      <>
        {head}
        <div className="space-y-6 p-6"><Skeleton className="h-28" /><div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]"><Skeleton className="h-80" /><Skeleton className="h-80" /></div></div>
      </>
    )
  if (!d.total)
    return (
      <>
        {head}
          <Empty title={{ eval: 'No evaluation conversations yet', demo: 'No demo chats yet' }[scope as string] ?? 'Waiting for the first NDRs'}>
            {scope === 'eval' ? 'Conversations started through the evaluation API appear here.' : scope === 'demo' ? 'Chats started from the public demo page appear here.' : 'NDRs appear here as soon as they are read from the TMS. Check the sync status in the sidebar.'}
          </Empty>
      </>
    )

  const maxReason = Math.max(...d.by_reason.map((r) => r.total))
  return (
    <>
      {head}
      <Headline d={d} scope={scope} />
      <RouteLine d={d} scope={scope} />
      <div className="grid min-w-0 lg:grid-cols-[minmax(0,1fr)_19rem] [&>*]:min-w-0">
        <div className="space-y-8 px-4 py-6 sm:px-6">
          <Section title="Needs the desk" note={d.needs_human ? `${num(d.needs_human_after_reply)} of ${num(d.needs_human)} after the customer wrote. Most urgent first.` : undefined}><DeskList scope={scope} /></Section>
          <Section title="Latest customer replies"><Latest scope={scope} /></Section>
        </div>
        <aside aria-label="In progress" className="border-line space-y-8 px-4 py-6 max-lg:border-t sm:px-6 lg:border-l">
          <Section title="In progress"><Now d={d} scope={scope} /></Section>
          <Section title="Why deliveries failed">
            <ul className="space-y-3">
              {d.by_reason.map((r) => (
                <li key={r.key}>
                  <Link to={`/queue?view=all&reason=${r.key}${scope === 'pilot' ? '' : `&scope=${scope}`}`} className="group block">
                    <span className="mb-1 flex justify-between">
                      <span className="text-ink group-hover:underline">{REASON[r.key] ?? r.key}</span>
                      <span className="text-ink">{num(r.total)} <span className="text-muted">({Math.round((100 * r.total) / d.total)}%)</span></span>
                    </span>
                    <Bar value={r.total} max={maxReason} />
                  </Link>
                </li>
              ))}
            </ul>
          </Section>
          {d.replayed > 0 && <p className="border-line text-muted border-t pt-4 text-[0.8125rem]">Demo data: on {num(d.replayed)} of these shipments the customer's side is invented and played by a script. The agent and its TMS calls are not.</p>}
        </aside>
      </div>
    </>
  )
}

export const StateTag = ({ state, takeover, desk }: { state: string; takeover?: { by: string } | null; desk?: boolean }) => {
  const s = STATE[state] ?? { label: state, tone: 'neutral' as const }
  return takeover ? <Tag tone="amber">With {takeover.by}</Tag> : desk ? <Tag tone="amber">Needs the desk</Tag> : <Tag tone={s.tone}>{s.label}</Tag>
}
