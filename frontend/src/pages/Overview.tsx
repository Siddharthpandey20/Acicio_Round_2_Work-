import { useQuery } from '@tanstack/react-query'
import { ArrowRight, CircleCheck, MessageCircle } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api, useOverview, useSession, type Overview as Data, type QueuePage, type Row, type Scope } from '../api'
import { Bar, Funnel, type Fill } from '../charts'
import { REASON, ago, inr, minutes, num } from '../labels'
import { useHealth } from '../Layout'
import { ScopePicker, StateOf, courierRun, slotText, stages } from '../parts'
import { Empty, Failed, Hint, PageHead, Panel, Segmented, Skeleton, Synthetic, Tag, cx, toneFill } from '../ui'

const link = 'text-ink inline-flex items-center gap-1 text-sm font-medium whitespace-nowrap hover:underline'

/** The four numbers the client asked for. Each says what it divides by and opens its list. */
function Metrics({ d, scope }: { d: Data; scope: Scope }) {
  const s = scope === 'pilot' ? '' : `&scope=${scope}`
  const cost = d.cost.per_fix_inr
  const booked = d.booked_rate ?? (d.contacted ? Math.round((1000 * d.reattempts_booked) / d.contacted) / 10 : 0)
  const cells: { label: string; estimate?: boolean; value: string; note: string; to: string; part: number | null; tone: Fill; soft?: boolean; hint: string }[] = [
    { label: 'Contacted', value: num(d.contacted), note: `of ${num(d.total)} failed`, part: d.total ? d.contacted / d.total : 0, tone: 'ink', to: `/queue?view=contacted${s}`, hint: 'Failed deliveries that got our first message.' },
    { label: 'Resolved', value: num(d.fixed), note: d.contacted ? `${d.fix_rate_of_contacted ?? 0}% of contacted, ${d.fix_rate_of_replied ?? 0}% of ${num(d.replied)} who replied` : 'Nobody contacted yet', part: d.contacted ? d.fixed / d.contacted : 0, tone: 'ok', to: `/queue?view=resolved${s}`, hint: `A new slot is booked in the TMS and nothing is left for the desk. Not a delivery yet.` },
    { label: 'Rescued', value: d.rescued_rate === null ? 'Not measurable yet' : `${d.rescued_rate}%`, note: d.rescued_rate === null ? `Re-attempts booked: ${num(d.reattempts_booked)} (${booked}% of contacted). Delivery not confirmed yet.` : `${num(d.delivered)} of ${num(d.contacted)} contacted`, part: d.rescued_rate === null ? null : d.rescued_rate / 100, tone: 'ok', soft: d.rescued_rate === null, to: `/queue?view=delivered${s}`, hint: 'Contacted parcels that the TMS later reports as delivered. We never guess it from a booking.' },
    { label: 'Time to resolve', value: d.median_resolve_min === null ? 'None yet' : minutes(d.median_resolve_min), note: `median · target 2 h${d.backlog_resolve_min == null ? '' : ` · from the failed attempt: ${minutes(d.backlog_resolve_min)}`}`, part: d.median_resolve_min === null ? null : Math.min(1, d.median_resolve_min / 120), tone: d.median_resolve_min !== null && d.median_resolve_min > 120 ? 'warn' : 'ok', to: '/analytics', hint: 'From our first message until the TMS accepts the change.' },
    { label: 'Cost per change', estimate: true, value: cost === null ? 'None yet' : inr(cost), note: `limit ${inr(d.cost.target_inr)} · ${num(d.contacted)} messaged, ${num(d.replied)} replied so far`, part: cost === null ? null : Math.min(1, cost / d.cost.target_inr), tone: cost !== null && cost > d.cost.target_inr ? 'warn' : 'ok', to: '/analytics', hint: 'For each change the TMS accepted, at an assumed price per message. Desk time is not in it. The cost per delivered parcel is not known until the TMS reports deliveries.' },
  ]
  return (
    <section aria-label="Main numbers" className="bg-card border-line grid grid-cols-2 border-b xl:grid-cols-5">
      {cells.map((c) => (
        <div key={c.label} className="border-line relative px-4 py-4 nth-[-n+4]:border-b odd:border-r last:col-span-2 last:border-r-0! sm:px-6 xl:last:col-span-1 xl:px-5 xl:border-r xl:border-b-0! xl:last:border-r-0">
          <span className="text-body flex h-5 items-center gap-1.5 text-sm"><span className="whitespace-nowrap">{c.label}</span><span className="relative z-10"><Hint label={`About ${c.label.toLowerCase()}`}>{c.hint}</Hint></span></span>
          <span className="flex items-center gap-2"><Link to={c.to} className={cx('sign after:absolute after:inset-0 hover:underline hover:decoration-2 hover:underline-offset-4', c.soft ? 'text-muted block text-xl leading-9' : 'text-ink text-metric block')}>{c.value}</Link>{c.estimate && <Tag>Estimate</Tag>}</span>
          <span className="mt-2 block">{c.part === null ? <span className="hatch block h-2 rounded-r-[4px]" aria-hidden="true" /> : <Bar value={c.part} max={1} tone={c.tone} />}</span>
          <span className="text-muted mt-1.5 block text-sm">{c.note}</span>
        </div>
      ))}
    </section>
  )
}

function Attention({ scope, d }: { scope: Scope; d: Data }) {
  const me = useSession().data?.name
  const { data, isPending, error, refetch } = useQuery({ queryKey: ['queue', 'desk-top', scope], queryFn: () => api<QueuePage>(`/ops/shipments?view=desk&per_page=5&scope=${scope}`), refetchInterval: 10_000 })
  const s = scope === 'pilot' ? '' : `&scope=${scope}`
  return (
    <Panel title="Needs attention" action={!!data?.total && <Link to={`/queue?view=desk${s}`} className={link}>All {num(data.total)} <ArrowRight size={14} /></Link>} className="flex flex-col">
      {error ? <Failed error={error} retry={refetch} /> : isPending ? <Skeleton className="h-56" /> : !data.rows.length ? (
        <div className="my-auto flex flex-col items-center gap-2 py-6 text-center"><CircleCheck size={26} className="text-ok-mark" aria-hidden="true" /><p className="text-ink font-medium">Nobody is waiting for the desk</p></div>
      ) : (
        <ul className="-mx-2">
          {data.rows.map((r) => (
            <li key={r.awb}><Link to={`/shipments/${r.awb}`} className="hover:bg-canvas grid grid-cols-[4px_minmax(0,1fr)_auto] items-center gap-3 rounded px-2 py-2">
              <span aria-hidden="true" className={cx('h-9 rounded-full', r.priority.level === 'high' ? 'bg-bad-mark' : 'bg-warn-mark')} />
              <span className="min-w-0"><span className="text-ink block truncate font-medium">{r.needs_human?.reason ?? r.next_action}</span><span className="text-muted block truncate text-sm">{r.call_again_at && `${r.next_action} · `}{r.name_masked}, {r.city}{r.takeover && ` · with ${r.takeover.by === me ? 'you' : r.takeover.by}`}</span></span>
              <span className="text-muted text-sm">{ago(r.needs_human?.at ?? r.takeover?.at ?? null)}</span>
            </Link></li>
          ))}
        </ul>
      )}
      <Link to={`/queue?view=tms${s}`} className="border-line group mt-auto flex items-center justify-between border-t pt-3 text-sm"><span className="group-hover:underline">TMS changes not confirmed</span><span className={cx('font-semibold', d.pending_tms ? 'text-warn' : 'text-ink')}>{num(d.pending_tms)}</span></Link>
      <Link to={`/queue?view=disputed${s}`} className="group flex items-center justify-between pt-2 text-sm"><span className="group-hover:underline">Disputes open</span><span className={cx('font-semibold', d.disputes_open ? 'text-warn' : 'text-ink')}>{num(d.disputes_open)}</span></Link>
    </Panel>
  )
}

function Preview({ scope }: { scope: Scope }) {
  const [which, setWhich] = useState<'replies' | 'priority'>('replies')
  const navigate = useNavigate()
  const s = scope === 'pilot' ? '' : `&scope=${scope}`
  const { data } = useQuery({
    queryKey: ['queue', 'preview', which, scope],
    queryFn: () => api<QueuePage>(`/ops/shipments?${which === 'replies' ? 'view=all&replied=true&sort=activity' : 'view=open'}&per_page=6&scope=${scope}`),
    refetchInterval: 10_000,
  })
  const next = (r: Row) => (r.booking && r.done && !r.dispute_open ? `${r.hub_booking ? 'Moved with the hub to' : 'Booked'} ${slotText(courierRun(r)!)}` : r.next_action)
  return (
    <Panel title="Queue" action={<span className="flex items-center gap-4"><Segmented label="Queue preview" value={which} onChange={setWhich} items={[{ key: 'replies', label: 'Latest replies' }, { key: 'priority', label: 'Top priority' }]} /><Link to={which === 'replies' ? `/queue?view=all&replied=true&sort=activity${s}` : `/queue?view=open${s}`} className={cx(link, 'max-sm:hidden')}>Open queue <ArrowRight size={14} /></Link></span>}>
      {!data ? <Skeleton className="h-60" /> : !data.rows.length ? <Empty title="No customer has replied yet" /> : (
        <table className="w-full table-fixed text-left">
          <thead className="text-muted text-xs"><tr className="border-line border-b"><th className="pb-1.5 font-medium">Customer</th><th className="w-[21%] pb-1.5 font-medium max-[90rem]:hidden">Why it failed</th><th className="w-46 pb-1.5 font-medium">Status</th><th className="w-[30%] pb-1.5 font-medium max-md:hidden">Next</th><th className="w-16 pb-1.5 text-right font-medium max-sm:hidden">{which === 'replies' ? 'Replied' : 'Failed'}</th></tr></thead>
          <tbody className="divide-line divide-y">
            {data.rows.map((r) => (
              <tr key={r.awb} onClick={() => navigate(`/shipments/${r.awb}`)} className="hover:bg-canvas h-10 cursor-pointer [&>td]:truncate [&>td]:pr-3">
                <td><Link to={`/shipments/${r.awb}`} onClick={(e) => e.stopPropagation()} className="text-ink font-medium hover:underline">{r.name_masked}</Link> <span className="text-muted text-sm">{r.city}</span>{r.unread > 0 && !r.done && <MessageCircle size={13} className="text-warn-mark ml-1.5 inline" aria-label="Unanswered" />}</td>
                <td className="max-[90rem]:hidden">{REASON[r.reason] ?? r.reason}</td>
                <td className="text-sm"><StateOf r={r} /></td>
                <td className="max-md:hidden">{next(r)}</td>
                <td className="text-muted pr-0! text-right text-sm max-sm:hidden">{ago(which === 'replies' ? r.last_customer_at : r.attempted_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  )
}

function Health({ d }: { d: Data }) {
  const health = useHealth()
  return (
    <section aria-label="System" className="border-line-2 rounded-lg border border-dashed p-4 sm:p-5">
      <h2 className="sign mb-2 text-lg">System</h2>
      <dl className="divide-line divide-y text-sm">
        {health.map((h) => <div key={h.key} className="flex items-center justify-between gap-3 py-2"><dt className="text-ink flex items-center gap-2"><span aria-hidden="true" className={cx('size-2 rounded-full', toneFill(h.tone))} />{h.label}</dt><dd className="text-muted text-right">{h.text}</dd></div>)}
        <div className="flex justify-between gap-3 py-2"><dt className="text-ink whitespace-nowrap">First message</dt><dd className="text-muted text-right">{minutes(d.median_first_contact_min).toLowerCase()} (median){d.backlog_first_contact_min != null && <span className="block text-xs">from the failed attempt: {minutes(d.backlog_first_contact_min)}</span>}</dd></div>
        <div className="flex justify-between gap-3 py-2"><dt className="text-ink">Returns confirmed</dt><dd><Link to="/queue?view=returned" className="text-ink font-medium hover:underline">{num(d.rto_confirmed)}</Link></dd></div>
        <div className="flex justify-between gap-3 py-2"><dt className="text-ink">Asked us to stop</dt><dd><Link to="/queue?view=all&state=OPTED_OUT" className="text-ink font-medium hover:underline">{num(d.opted_out)}</Link></dd></div>
      </dl>
      <Link to="/studio" className={cx(link, 'mt-2')}>Integration checks <ArrowRight size={14} /></Link>
    </section>
  )
}

export function Overview() {
  const [scope, setScope] = useState<Scope>('pilot')
  const { data: d, error, isPending, refetch } = useOverview(scope)
  const head = <PageHead title="Overview" sub={d && <Synthetic n={d.replayed} />}><ScopePicker value={scope} onChange={setScope} /></PageHead>
  if (error && !d) return <>{head}<div className="p-6"><Failed error={error} retry={refetch} /></div></>
  if (isPending) return <>{head}<div className="space-y-4 p-6"><Skeleton className="h-28" /><div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_21rem]"><Skeleton className="h-72" /><Skeleton className="h-72" /></div></div></>
  if (!d.total) return <>{head}<Empty title={{ eval: 'No evaluation conversations yet', demo: 'No demo chats yet' }[scope as string] ?? 'Waiting for the first NDRs'}>{scope === 'pilot' ? 'They appear as soon as they are read from the TMS.' : 'They appear here as soon as one starts.'}</Empty></>
  return (
    <>
      {head}
      <Metrics d={d} scope={scope} />
      <div className="grid gap-4 p-4 sm:p-6 xl:grid-cols-[minmax(0,1fr)_21rem] [&>*]:min-w-0">
        <Panel title="Recovery funnel" note={<span className="inline-flex items-center gap-1.5">from “Replied” on, scaled to replies <Hint>Few customers have replied so far, so the right half is a zoom. Within each half the heights are true to scale.</Hint></span>} action={<Link to="/analytics" className={link}>Analytics <ArrowRight size={14} /></Link>}>
          <Funnel {...stages(d, scope)} />
        </Panel>
        <Attention scope={scope} d={d} />
        <Preview scope={scope} />
        <Health d={d} />
      </div>
    </>
  )
}
