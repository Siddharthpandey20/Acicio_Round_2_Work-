import { useQuery } from '@tanstack/react-query'
import { ArrowRight, ChevronDown } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { api, useOverview, type Scope } from '../api'
import { Bar, Hours, Ranked, Split, type Fill } from '../charts'
import { LANG, REASON, dateTime, inr, num } from '../labels'
import { ScopePicker } from '../parts'
import { VERDICT, range, type Dispute, type Insight, type Intelligence as Data } from '../studio'
import { Empty, Failed, Hint, More, PageHead, Panel, Segmented, Skeleton, Status, Synthetic, cx } from '../ui'

const TONE: Record<string, Fill> = { delivered: 'ok', booked: 'info', changed: 'ink', unconfirmed: 'warn', returned: 'bad', stopped: 'neutral', desk: 'warn', open: 'soft', new: 'soft' }

/** What is at stake, and where each parcel stands. */
function Exposure({ d, s }: { d: Data; s: string }) {
  const l = d.ledger
  const view: Record<string, string> = { delivered: 'view=delivered', booked: 'view=resolved', changed: 'view=waiting&state=changed', unconfirmed: 'view=tms', returned: 'view=returned', stopped: 'view=closed', desk: 'view=desk', open: 'view=waiting&state=talking,no_reply', new: 'view=waiting&state=new' }
  return (
    <section className="mx-4 mt-4 grid items-start gap-4 sm:mx-6 sm:mt-6 lg:grid-cols-[21rem_minmax(0,1fr)]">
      <div className="bg-card border-line border-t-sign h-full rounded-lg border border-t-4 p-5">
        <h2 className="text-muted flex flex-wrap items-center gap-1.5 text-sm">Exposure if nothing more is rescued <span className="border-line-2 rounded border px-1 text-xs">Estimate</span></h2>
        <p className="sign text-ink mt-2 text-[2rem] leading-9">{range(l.unresolved.return_cost)}</p>
        <p className="text-muted mt-1 text-sm">{num(l.unresolved.count)} open parcels at {inr(l.rate_inr[0])} to {inr(l.rate_inr[1])} each (client figure)</p>
        <dl className="border-line mt-5 grid grid-cols-3 gap-3 border-t pt-4">
          {([['Resolved', l.resolved], ['Delivered', l.delivered], ['Returning', l.returned]] as const).map(([k, v]) => <div key={k}><dt className="text-muted text-xs">{k}</dt><dd className="sign text-ink text-xl">{num(v)}</dd></div>)}
        </dl>
      </div>
      <Panel className="h-full" title="Where every parcel stands" note={`${num(l.total)} parcels, each counted once`}>
        <Split label="Parcels by outcome" parts={l.lines.filter((x) => x.count > 0 || x.key === 'delivered').map((x) => ({ key: x.key, label: x.label, value: x.count, tone: TONE[x.key], to: view[x.key] && `/queue?${view[x.key]}${s}` }))} />
        <More className="mt-3" label="Order value and return cost">
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Order value and return cost by outcome">
            <table className="w-full min-w-[32rem] text-left text-sm">
              <thead className="text-muted text-xs"><tr className="border-line border-b"><th className="py-1.5 pr-3 font-medium">Outcome</th><th className="px-3 py-1.5 text-right font-medium">Parcels</th><th className="px-3 py-1.5 text-right font-medium">Order value</th><th className="py-1.5 pl-3 text-right font-medium">Cost if returned (estimate)</th></tr></thead>
              <tbody className="divide-line divide-y">{l.lines.map((x) => <tr key={x.key}><th scope="row" title={x.note} className="text-ink py-1.5 pr-3 font-normal">{x.label}</th><td className="px-3 py-1.5 text-right">{num(x.count)}</td><td className="px-3 py-1.5 text-right">{inr(x.order_value)}</td><td className="py-1.5 pl-3 text-right whitespace-nowrap">{x.key === 'delivered' ? 'None' : range(x.return_cost)}</td></tr>)}</tbody>
            </table>
          </div>
        </More>
      </Panel>
    </section>
  )
}

function Pattern({ i, s }: { i: Insight; s: string }) {
  const [open, setOpen] = useState(false)
  const to = i.link && `/queue?${new URLSearchParams({ view: 'all', ...Object.fromEntries(Object.entries(i.link).filter(([, v]) => v)) })}${s}`
  return (
    <li>
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="hover:bg-canvas -mx-2 grid w-[calc(100%+1rem)] grid-cols-[minmax(0,1fr)_auto] items-center gap-x-5 gap-y-1 rounded px-2 py-2.5 text-left md:grid-cols-[minmax(0,1fr)_7rem_9rem_9.5rem_1rem]">
        <span className="text-ink font-medium">{i.title}</span>
        <span className="max-md:order-3 max-md:col-span-2"><Bar value={i.share} max={100} tone={i.kind === 'data' ? 'warn' : 'ink'} /></span>
        <span className="text-right text-sm md:text-left"><span className="text-ink font-semibold">{Math.round(i.share)}%</span> <span className="text-muted">{num(i.records)} of {num(i.of)}</span></span>
        <span className="text-muted truncate text-sm max-md:hidden">{i.owner}</span>
        <ChevronDown size={15} aria-hidden="true" className={cx('text-muted transition-transform max-md:hidden', open && 'rotate-180')} />
      </button>
      {open && (
        <dl className="bg-canvas mb-3 grid gap-x-8 gap-y-3 rounded-md px-4 py-3 text-sm md:grid-cols-3">
          <div><dt className="text-muted text-xs">What it means</dt><dd className="text-ink">{i.meaning}</dd></div>
          <div><dt className="text-muted text-xs">Not known</dt><dd className="text-ink">{i.limit}</dd></div>
          <div><dt className="text-muted text-xs">Next step, {i.owner}</dt><dd className="text-ink">{i.action}{to && <Link to={to} className="mt-1 flex w-fit items-center gap-1 font-medium hover:underline">Open the parcels <ArrowRight size={13} /></Link>}</dd></div>
          {i.small && <p className="text-warn md:col-span-3">Fewer than 30 records. Too few to act on alone.</p>}
        </dl>
      )}
    </li>
  )
}

const DisputeRow = ({ r }: { r: Dispute }) => (
  <li>
    <Link to={`/shipments/${r.awb}?tab=dispute`} className="hover:bg-canvas -mx-2 grid gap-x-5 gap-y-1 rounded px-2 py-2.5 sm:grid-cols-2 xl:grid-cols-[10rem_minmax(0,1fr)_minmax(0,1fr)_7rem]">
      <span><span className="text-ink block font-mono text-sm">{r.awb}</span><span className="text-muted text-sm">{r.name_masked}, {r.city}</span></span>
      <span><span className="text-muted block text-xs">Customer says</span><span className="text-ink">{r.claims.map((c) => c.text).join('. ')}</span></span>
      <span><span className="text-muted block text-xs">Courier recorded</span><span className="text-ink">{r.carrier.remark || REASON[r.carrier.reason]}</span></span>
      <span className="xl:text-right"><Status tone={r.status === 'open' ? 'warn' : 'ok'}>{r.status === 'open' ? 'Open' : VERDICT[r.decision!.verdict]}</Status><span className="text-muted block text-xs">{dateTime(r.at)}</span></span>
    </Link>
  </li>
)

/** Is one brand or city worse than the rest? The two shares side by side. */
const Spread = ({ d }: { d: Data }) => (
  <Panel title="Does one brand or city stand out?" action={<Hint left>Every group with 30 or more parcels is compared with all the others. A difference is named only when chance would hardly give it.</Hint>}>
    <div className="space-y-5">
      {d.spread.map((s) => {
        const list = s.stands_out.length ? s.stands_out : [s.largest]
        return (
          <div key={s.field}>
            <p className="flex items-center justify-between gap-3"><span className="text-ink font-medium">{s.label}</span><Status tone={s.stands_out.length ? 'warn' : 'ok'}>{s.stands_out.length ? `${s.stands_out.length} to look at` : `None of ${s.groups}`}</Status></p>
            {list.map((x) => (
              <div key={x.group + x.reason} className="mt-2 grid grid-cols-[7.5rem_minmax(0,1fr)_3rem] items-center gap-x-3 gap-y-1 text-sm">
                <span className="text-muted col-span-3">{!s.stands_out.length && 'Largest gap, normal for this many comparisons: '}{(REASON[x.reason] ?? x.reason).toLowerCase()}</span>
                <span className="text-ink truncate">{x.group}</span><Bar value={x.share} max={60} tone={s.stands_out.length ? 'warn' : 'ink'} /><span className="text-right">{x.share}%</span>
                <span className="text-muted">Everyone else</span><Bar value={x.others} max={60} tone="neutral" /><span className="text-right">{x.others}%</span>
              </div>
            ))}
          </div>
        )
      })}
    </div>
  </Panel>
)

export default function Intelligence() {
  const [scope, setScope] = useState<Scope>('pilot')
  const [kind, setKind] = useState<'act' | 'data'>('act')
  const { data: d, error, isPending, refetch } = useQuery({ queryKey: ['intelligence', scope], queryFn: () => api<Data>(`/ops/intelligence?scope=${scope}`), refetchInterval: 30_000 })
  const { data: o } = useOverview(scope)
  const s = scope === 'pilot' ? '' : `&scope=${scope}`
  const head = <PageHead title="Recovery Intelligence" sub={d && <Synthetic n={d.replayed} />}><ScopePicker value={scope} onChange={setScope} /></PageHead>
  if (error && !d) return <>{head}<div className="p-6"><Failed error={error} retry={refetch} /></div></>
  if (isPending) return <>{head}<div className="space-y-6 p-6"><Skeleton className="h-52" /><Skeleton className="h-72" /></div></>
  if (!d.total) return <>{head}<Empty title="Nothing to analyse yet">Findings appear once shipments are read from the TMS.</Empty></>
  const act = d.insights.filter((i) => i.kind === 'recovery' || i.kind === 'cost')
  const gaps = d.insights.filter((i) => i.kind === 'data')
  const night = d.insights.find((i) => i.hours)
  const pct = (n: number) => `${Math.round((100 * n) / d.total)}%`
  return (
    <>
      {head}
      <Exposure d={d} s={s} />
      <div className="grid gap-4 p-4 sm:p-6 lg:grid-cols-2 xl:grid-cols-3 [&>*]:min-w-0">
        <Panel title="Why deliveries failed" note={`n = ${num(d.total)}`}>{o && <Ranked rows={o.by_reason.map((r) => ({ key: r.key, label: REASON[r.key] ?? r.key, value: r.total, note: pct(r.total), to: `/queue?view=all&reason=${r.key}${s}` }))} />}</Panel>
        <Panel title="Customer languages" note={`n = ${num(d.total)}`} action={<Hint left>The language the customer writes in. Until they write, the one on file or the usual one for their city.</Hint>}>{o && <Ranked rows={o.by_language.map((r) => ({ key: r.key, label: LANG[r.key as keyof typeof LANG] ?? r.key, value: r.total, note: pct(r.total), to: `/queue?view=all&language=${r.key}${s}` }))} />}</Panel>
        {night?.hours && (
          <Panel title="When failures are recorded" note={`n = ${num(night.of)}`} className="max-xl:lg:col-span-2">
            <Hours hours={night.hours} />
            <p className="mt-3 flex items-start gap-2 text-sm"><span aria-hidden="true" className="bg-warn-mark mt-1 size-2.5 shrink-0 rounded-[3px]" /><span><span className="text-ink font-medium">{Math.round(night.share)}% between 9 pm and 6 am.</span> Probably entry time, not visit time.</span></p>
          </Panel>
        )}
        <Panel className="lg:col-span-2 xl:col-span-3" title="Patterns" action={<Segmented label="Kind of pattern" value={kind} onChange={setKind} items={[{ key: 'act', label: `Where to act (${act.length})` }, { key: 'data', label: `Gaps in courier data (${gaps.length})` }]} />}>
          <ul className="divide-line divide-y">{(kind === 'act' ? act : gaps).map((i) => <Pattern key={i.key} i={i} s={s} />)}</ul>
        </Panel>
        <Panel className="self-start lg:col-span-1 xl:col-span-2" title="Disputed attempts" note={d.disputes.total ? `${num(d.disputes.open)} open, ${num(d.disputes.replied)} customers replied` : undefined} action={d.disputes.open > 0 && <Link to={`/queue?view=disputed${s}`} className="text-ink inline-flex items-center gap-1 text-sm font-medium hover:underline">In the queue <ArrowRight size={14} /></Link>}>
          {d.disputes.total ? <ul className="divide-line divide-y">{d.disputes.rows.map((r) => <DisputeRow key={r.awb} r={r} />)}</ul> : <p className="text-muted py-6 text-center">None of {num(d.disputes.replied)} customers who replied disputes the courier</p>}
        </Panel>
        {d.spread.length > 0 && <Spread d={d} />}
      </div>
    </>
  )
}
