import { useQuery } from '@tanstack/react-query'
import { ArrowRight } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { api, type Scope } from '../api'
import { REASON, dateTime, inr, num } from '../labels'
import { VERDICT, range, type Dispute, type Insight, type Intelligence as Data } from '../studio'
import { Bar, Empty, Failed, PageHead, Section, Skeleton, Tag, cx } from '../ui'
import { ScopePicker } from './Overview'

const TONE: Record<string, 'teal' | 'amber' | 'red' | 'ink' | 'neutral'> = { delivered: 'teal', awaiting: 'ink', changed: 'ink', returned: 'red', stopped: 'neutral', desk: 'amber', open: 'amber', new: 'amber' }

function Money({ d }: { d: Data }) {
  const l = d.ledger
  const cells: [string, string, string, string?][] = [
    ['Unresolved exposure', range(l.unresolved.return_cost), `Estimate if all ${num(l.unresolved.count)} unresolved parcels came back`, 'text-amber'],
    ['Changes the TMS accepted', num(l.accepted.count), 'Outcome not known yet, so not a saving'],
    ['Delivered', num(l.delivered), l.delivered ? 'Reported by the TMS' : `The TMS has reported none of ${num(l.booked)} re-attempts yet`, l.delivered ? 'text-teal' : undefined],
    ['Returns confirmed', num(l.returned), l.returned ? `About ${range([l.returned * l.rate_inr[0], l.returned * l.rate_inr[1]])}` : 'The TMS accepted none', l.returned ? 'text-red' : undefined],
  ]
  return (
    <>
      <dl className="border-line divide-line grid border-b max-lg:grid-cols-2 max-lg:gap-y-4 max-lg:py-4 lg:grid-cols-4 lg:divide-x">
        {cells.map(([k, v, note, tone]) => (
          <div key={k} className="px-4 sm:px-6 lg:py-4"><dt className="text-muted text-[0.8125rem]">{k}</dt><dd className={cx('text-xl leading-snug font-semibold tracking-[-0.01em]', tone ?? 'text-ink')}>{v}<span className="text-muted block text-xs font-normal tracking-normal">{note}</span></dd></div>
        ))}
      </dl>
      {d.replayed > 0 && <p className="bg-amber-soft text-amber px-4 py-2 text-[0.8125rem] sm:px-6">{num(d.replayed)} of these shipments have demo replies played by a script. Their outcomes are not real customers' answers.</p>}
    </>
  )
}

function Ledger({ d }: { d: Data }) {
  const max = Math.max(...d.ledger.lines.map((l) => l.count))
  return (
    <Section title="Where every parcel stands" note={`Each parcel is in one line only, so the lines add up to ${num(d.ledger.total)}. The return cost is the client's estimate of ${inr(d.ledger.rate_inr[0])} to ${inr(d.ledger.rate_inr[1])} each.`}>
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Parcels by outcome">
        <table className="w-full min-w-[40rem] text-left">
          <thead className="text-muted text-xs"><tr className="border-line border-b"><th className="py-2 pr-3 font-medium">Outcome</th><th className="w-40 px-3 py-2 font-medium">Parcels</th><th className="px-3 py-2 text-right font-medium">Order value</th><th className="py-2 pl-3 text-right font-medium">Cost if returned</th></tr></thead>
          <tbody className="divide-line divide-y">{d.ledger.lines.map((l) => (
            <tr key={l.key}>
              <th scope="row" className="py-2 pr-3 font-normal"><span className="text-ink block font-medium">{l.label}</span><span className="text-muted text-xs">{l.note}</span></th>
              <td className="px-3 py-2"><span className="flex items-center gap-2"><Bar value={l.count} max={max} tone={TONE[l.key]} /><span className="text-ink w-12 text-right">{num(l.count)}</span></span></td>
              <td className="px-3 py-2 text-right">{inr(l.order_value)}</td>
              <td className="py-2 pl-3 text-right whitespace-nowrap">{l.key === 'delivered' ? <span className="text-muted">None</span> : range(l.return_cost)}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </Section>
  )
}

function Hours({ hours }: { hours: number[] }) {
  const max = Math.max(...hours)
  return (
    <figure className="mt-3 max-w-sm">
      <div className="flex h-14 items-end gap-[2px]" role="img" aria-label={`Attempts by hour of the day: ${hours.map((n, h) => `${h}:00 ${n}`).join(', ')}`}>
        {hours.map((n, h) => <span key={h} title={`${h}:00, ${num(n)} attempts`} className={cx('flex-1 rounded-t-[2px]', h >= 21 || h < 6 ? 'bg-amber-mark' : 'bg-line-2')} style={{ height: `${max ? (100 * n) / max : 0}%`, minHeight: n ? 2 : 0 }} />)}
      </div>
      <figcaption className="text-muted border-line-2 flex justify-between border-t pt-1 text-xs"><span>Midnight</span><span>Noon</span><span>11 pm</span></figcaption>
    </figure>
  )
}

function Finding({ i, scope }: { i: Insight; scope: Scope }) {
  const link = i.link && `/queue?${new URLSearchParams({ view: 'all', ...(scope === 'pilot' ? {} : { scope }), ...Object.fromEntries(Object.entries(i.link).filter(([, v]) => v)) })}`
  return (
    <li className="grid gap-x-8 gap-y-2 py-5 first:pt-1 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div>
        <h3 className="text-ink font-semibold">{i.title}</h3>
        <p className="mt-1.5 flex items-center gap-3"><span className="w-28 shrink-0"><Bar value={i.share} max={100} tone={i.kind === 'data' ? 'amber' : 'ink'} /></span><span><span className="text-ink font-semibold">{num(i.records)}</span> of {num(i.of)} {i.of_label} ({i.share}%)</span></p>
        {i.small && <p className="text-amber mt-1 text-xs">Fewer than 30 records. Too few to act on alone.</p>}
        {i.hours && <Hours hours={i.hours} />}
      </div>
      <div className="space-y-1.5">
        <p>{i.meaning}</p>
        <p className="text-muted text-[0.8125rem]">Not known: {i.limit}</p>
        <p className="text-ink"><span className="font-medium">{i.owner}:</span> {i.action}{link && <Link to={link} className="text-teal ml-1.5 inline-flex items-center gap-1 font-medium whitespace-nowrap hover:underline">See parcels <ArrowRight size={13} /></Link>}</p>
      </div>
    </li>
  )
}

function Spread({ d }: { d: Data }) {
  if (!d.spread.length) return null
  return (
    <Section title="Does one brand or city fail differently?" note="We compare every group with 30 or more parcels against all the others, and only name a difference that chance would hardly give.">
      <ul className="divide-line divide-y">{d.spread.map((s) => (
        <li key={s.field} className="py-3 first:pt-0">
          <p className="text-ink font-medium">{s.stands_out.length ? `${s.label}: ${s.stands_out.length} ${s.stands_out.length === 1 ? 'difference' : 'differences'} worth a look` : `${s.label}: no, none of the ${s.groups} stands out`}</p>
          {(s.stands_out.length ? s.stands_out : [s.largest]).map((x) => <p key={x.group + x.reason} className="text-muted text-[0.8125rem]">{!s.stands_out.length && 'Largest gap: '}{x.group}, {(REASON[x.reason] ?? x.reason).toLowerCase()}: {x.share}% of {num(x.of)}, against {x.others}% elsewhere.{!s.stands_out.length && ` A gap like this is normal among ${s.compared} comparisons.`}</p>)}
        </li>
      ))}</ul>
    </Section>
  )
}

function DisputeRow({ r }: { r: Dispute }) {
  return (
    <li>
      <Link to={`/shipments/${r.awb}?tab=dispute`} className="hover:bg-paper group -mx-2 grid gap-x-4 gap-y-1 rounded px-2 py-3 md:grid-cols-[10rem_minmax(0,1fr)_minmax(0,1fr)_10rem] md:items-center">
        <span><span className="text-ink block font-mono text-[0.8125rem]">{r.awb}</span><span className="text-muted text-xs">{r.name_masked}, {r.city}</span></span>
        <span><span className="text-muted block text-xs">Customer says</span><span className="text-ink">{r.claims.map((c) => c.text).join('. ')}</span></span>
        <span><span className="text-muted block text-xs">Courier recorded</span><span className="text-ink">{r.carrier.remark || REASON[r.carrier.reason]}</span></span>
        <span className="md:text-right">{r.status === 'open' ? <Tag tone="amber">Open since {dateTime(r.at)}</Tag> : <><Tag tone="teal">Decided</Tag><span className="text-muted mt-0.5 block text-xs">{VERDICT[r.decision!.verdict]}</span></>}</span>
      </Link>
    </li>
  )
}

export default function Intelligence() {
  const [scope, setScope] = useState<Scope>('pilot')
  const { data: d, error, isPending, refetch } = useQuery({ queryKey: ['intelligence', scope], queryFn: () => api<Data>(`/ops/intelligence?scope=${scope}`), refetchInterval: 30_000 })
  const head = <PageHead title="Recovery Intelligence" sub="Counted from recorded parcels. Nothing here is predicted."><ScopePicker value={scope} onChange={setScope} /></PageHead>
  if (error && !d) return <>{head}<div className="p-6"><Failed error={error} retry={refetch} /></div></>
  if (isPending) return <>{head}<div className="space-y-6 p-6"><Skeleton className="h-20" /><Skeleton className="h-72" /></div></>
  if (!d.total) return <>{head}<Empty title="Nothing to analyse yet">Findings appear once shipments are read from the TMS.</Empty></>
  const act = d.insights.filter((i) => i.kind === 'recovery' || i.kind === 'cost')
  const data = d.insights.filter((i) => i.kind === 'data')
  return (
    <>
      {head}
      <Money d={d} />
      <div className="max-w-6xl space-y-12 px-4 py-7 sm:px-6">
        {data.length > 0 && <Section title="What the courier data cannot tell us" note="Questions for the TMS team and the couriers. Each one makes parcels harder to rescue."><ul className="divide-line divide-y">{data.map((i) => <Finding key={i.key} i={i} scope={scope} />)}</ul></Section>}
        {act.length > 0 && <Section title="Where to act"><ul className="divide-line divide-y">{act.map((i) => <Finding key={i.key} i={i} scope={scope} />)}</ul></Section>}
        <Section title="Disputed attempts" note="The customer says the courier's reason is wrong. The agent keeps both versions and goes on rebooking. A person decides from the evidence.">
          {d.disputes.total ? (
            <>
              <p className="mb-2"><span className="text-ink font-medium">{num(d.disputes.open)} open</span> of {num(d.disputes.total)}, among {num(d.disputes.replied)} customers who replied.{d.disputes.decided.filter((x) => x.count).map((x) => ` ${x.label}: ${num(x.count)}.`)}</p>
              <ul className="divide-line border-line divide-y border-y">{d.disputes.rows.map((r) => <DisputeRow key={r.awb} r={r} />)}</ul>
            </>
          ) : <p className="border-line text-muted border-y py-4">None of the {num(d.disputes.replied)} customers who replied has disputed the courier's reason.</p>}
        </Section>
        <Spread d={d} />
        <Ledger d={d} />
      </div>
    </>
  )
}
