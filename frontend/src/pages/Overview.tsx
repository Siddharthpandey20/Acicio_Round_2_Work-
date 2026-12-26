import { ArrowRight, CircleCheck } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { api, useOverview, type Overview as Data, type QueuePage, type Scope } from '../api'
import { LANG, REASON, STATE, ago, inr, minutes, num, pct } from '../labels'
import { Bar, Empty, Failed, PageHead, Section, Skeleton, Tag, cx } from '../ui'

export function ScopePicker({ value, onChange }: { value: Scope; onChange: (s: Scope) => void }) {
  return (
    <label className="text-muted flex items-center gap-2">
      Showing
      <select className="field w-auto" value={value} onChange={(e) => onChange(e.target.value as Scope)}>
        <option value="pilot">Pilot shipments</option>
        <option value="eval">Evaluation API traffic</option>
        <option value="all">Everything</option>
      </select>
    </label>
  )
}

/** The route a failed delivery takes back to the customer. Each stop is a real count. */
function Route({ d }: { d: Data }) {
  const stops = [
    { label: 'Failed deliveries', value: d.total, note: `${num(d.open)} still open`, to: '/queue?view=all' },
    { label: 'Contacted', value: d.contacted, note: d.total ? `${pct(Math.round((1000 * d.contacted) / d.total) / 10)} of failed` : '', to: '/queue?view=waiting' },
    { label: 'Replied', value: d.replied, note: d.contacted ? `${pct(d.reply_rate)} of contacted` : '', to: '/queue?view=all&replied=true' },
    { label: 'Fixed in TMS', value: d.fixed, note: d.replied ? `${pct(d.fix_rate_of_replied)} of replied` : '', to: '/queue?view=resolved' },
    { label: 'Delivered', value: d.delivered, note: d.delivery_known ? 'Reported by TMS' : 'TMS has not reported any yet', to: '/queue?view=resolved' },
  ]
  return (
    <section aria-label="Rescue route" className="bg-ink rounded-lg px-5 py-5 text-white sm:px-6">
      <ol className="grid grid-cols-2 gap-y-6 sm:grid-cols-5">
        {stops.map((s, i) => {
          const last = i === stops.length - 1
          const reached = s.value > 0
          return (
            <li key={s.label} className={cx('relative', last && 'col-span-2 sm:col-span-1')}>
              <div className="mb-3 flex items-center" aria-hidden="true">
                <span className={cx('size-3 shrink-0 rounded-full border-2', reached ? (i >= 3 ? 'border-teal-bright bg-teal-bright' : 'border-white bg-white') : 'border-white/40')} />
                {!last && <span className={cx('h-0.5 flex-1', stops[i + 1].value > 0 ? 'bg-white/50' : 'bg-[repeating-linear-gradient(90deg,rgb(255_255_255/.35)_0_5px,transparent_5px_10px)]')} />}
              </div>
              <Link to={s.to} className="group block pr-3">
                <span className="block text-[1.75rem] leading-none font-semibold tracking-tight">{num(s.value)}</span>
                <span className="mt-1.5 block font-medium group-hover:underline">{s.label}</span>
                <span className="block text-[0.8125rem] text-white/65">{s.note}</span>
              </Link>
            </li>
          )
        })}
      </ol>
      <p className="mt-5 border-t border-white/12 pt-3 text-[0.8125rem] text-white/70">
        Fixed means the TMS accepted a new slot, a corrected address or a switch to prepaid. It is not a delivery until the courier reports one.
      </p>
    </section>
  )
}

const Fact = ({ label, value, note, tone }: { label: string; value: string; note?: string; tone?: 'amber' | 'red' }) => (
  <div className="border-line border-t py-3 first:border-0 sm:border-t-0 sm:border-l sm:py-0 sm:pl-5 sm:first:border-0 sm:first:pl-0">
    <dt className="text-muted text-[0.8125rem]">{label}</dt>
    <dd className={cx('mt-0.5 text-xl font-semibold', tone === 'amber' ? 'text-amber' : tone === 'red' ? 'text-red' : 'text-ink')}>{value}</dd>
    {note && <dd className="text-faint text-xs">{note}</dd>}
  </div>
)

function DeskList({ scope }: { scope: Scope }) {
  const { data, isPending, error, refetch } = useQuery({
    queryKey: ['queue', 'desk-top', scope],
    queryFn: () => api<QueuePage>(`/ops/shipments?view=desk&per_page=7&scope=${scope}`),
    refetchInterval: 10_000,
  })
  if (error) return <Failed error={error} retry={refetch} />
  if (isPending) return <Skeleton className="h-64" />
  if (!data.rows.length)
    return (
      <div className="flex items-center gap-2.5 py-3">
        <CircleCheck className="text-teal" size={18} />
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
                  {r.name_masked}, {r.city} · {r.brand} · {inr(r.amount)}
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
    queryFn: () => api<QueuePage>(`/ops/shipments?view=all&replied=true&sort=activity&per_page=8&scope=${scope}`),
    refetchInterval: 10_000,
  })
  if (!data) return <Skeleton className="h-64" />
  if (!data.rows.length) return <p className="text-muted py-6">No customer has replied yet. Use <Link to="/try" className="text-teal font-medium underline">Try as customer</Link> to send the first reply.</p>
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
    <PageHead title="Overview" sub="Every failed delivery deserves a second chance.">
      <ScopePicker value={scope} onChange={setScope} />
    </PageHead>
  )
  if (error && !d) return <>{head}<Failed error={error} retry={refetch} /></>
  if (isPending)
    return (
      <>
        {head}
        <Skeleton className="h-48" />
        <div className="mt-5 grid gap-5 lg:grid-cols-[3fr_2fr]"><Skeleton className="h-80" /><Skeleton className="h-80" /></div>
      </>
    )
  if (!d.total)
    return (
      <>
        {head}
        <Section title="No shipments yet">
          <Empty title={scope === 'eval' ? 'No evaluation conversations yet' : 'Waiting for the first NDRs'}>
            {scope === 'eval' ? 'Conversations started through the evaluation API appear here.' : 'NDRs appear here as soon as they are read from the TMS. Check the sync status in the sidebar.'}
          </Empty>
        </Section>
      </>
    )

  const maxReason = Math.max(...d.by_reason.map((r) => r.total))
  return (
    <>
      {head}
      <Route d={d} />
      {d.replayed > 0 && (
        <p className="text-muted mt-3 text-[0.8125rem]">
          {num(d.replayed)} of these shipments have customer replies replayed from the pilot pack's sample conversations. Their conversations and TMS writes went through the same agent as everyone else's.
        </p>
      )}

      <dl className="border-line bg-card mt-5 grid gap-x-5 rounded-lg border px-5 py-2 sm:grid-cols-3 sm:gap-y-5 sm:py-4 xl:grid-cols-6">
        <Fact label="Needs the desk" value={num(d.needs_human)} note={`${num(d.needs_human_after_reply)} after a customer reply`} tone={d.needs_human ? 'amber' : undefined} />
        <Fact label="Waiting for reply" value={num(d.waiting_reply)} note="One reminder, then the desk" />
        <Fact label="TMS not confirmed" value={num(d.pending_tms)} note="Retried automatically" tone={d.pending_tms ? 'amber' : undefined} />
        <Fact label="Median time to fix" value={minutes(d.median_resolve_min)} note="First message to TMS write. Target 2 h" />
        <Fact label="Returns confirmed" value={num(d.rto_confirmed)} note="Customer said yes to a return" tone={d.rto_confirmed ? 'red' : undefined} />
        <Fact label="Cost per fix" value={d.cost.per_fix_inr === null ? 'No data' : inr(d.cost.per_fix_inr)} note={`Estimate. Target under ${inr(d.cost.target_inr)}`} />
      </dl>

      <div className="mt-5 grid min-w-0 items-start gap-5 [&>*]:min-w-0 xl:grid-cols-[3fr_2fr]">
        <div className="grid min-w-0 gap-5 [&>*]:min-w-0">
          <Section title="Needs the desk now" note="Most urgent first">
            <DeskList scope={scope} />
          </Section>
          <Section title="Latest replies">
            <Latest scope={scope} />
          </Section>
        </div>
        <div className="grid min-w-0 gap-5 [&>*]:min-w-0">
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
          <Section title="Results by language" note="Of customers who replied">
            <table className="w-full text-left">
              <thead className="text-faint text-xs">
                <tr><th className="pb-1.5 font-medium">Language</th><th className="pb-1.5 text-right font-medium">Contacted</th><th className="pb-1.5 text-right font-medium">Replied</th><th className="pb-1.5 text-right font-medium">Fixed</th></tr>
              </thead>
              <tbody className="divide-line divide-y">
                {d.by_language.map((l) => (
                  <tr key={l.key}>
                    <td className="text-ink py-1.5">{LANG[l.key as keyof typeof LANG] ?? l.key}</td>
                    <td className="py-1.5 text-right">{num(l.contacted)}</td>
                    <td className="py-1.5 text-right">{num(l.replied)}</td>
                    <td className="py-1.5 text-right">{num(l.fixed)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Section>
          <p className="text-muted px-1 text-[0.8125rem]">
            For context, Dellivery states that about 18% of cash-on-delivery shipments fail the first attempt. That is the client's figure, not one measured here.
          </p>
        </div>
      </div>
    </>
  )
}

export const StateTag = ({ state, takeover }: { state: string; takeover?: { by: string } | null }) => {
  const s = STATE[state] ?? { label: state, tone: 'neutral' as const }
  return <Tag tone={s.tone}>{takeover ? `With ${takeover.by}` : s.label}</Tag>
}
