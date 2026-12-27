import { useState } from 'react'
import { Link } from 'react-router'
import { useOverview, type Breakdown, type Overview, type Scope } from '../api'
import { Against, Bar, Days, Ranked } from '../charts'
import { LANG, REASON, inr, minutes, num } from '../labels'
import { ScopePicker } from '../parts'
import { Empty, Failed, Hint, PageHead, Panel, Segmented, Skeleton, Synthetic, Tag, cx } from '../ui'

/** The share that gets through each step, one under the other. */
function Steps({ d }: { d: Overview }) {
  const steps = [
    { from: 'Failed', to: 'Contacted', n: d.contacted, of: d.total },
    { from: 'Contacted', to: 'Replied', n: d.replied, of: d.contacted, mark: 35, markLabel: 'Phone calls reached 35% (client figure)' },
    { from: 'Replied', to: 'Change accepted', n: d.accepted, of: d.replied },
    { from: 'Change accepted', to: 'Slot booked', n: d.reattempts_booked, of: d.accepted },
    { from: 'Slot booked', to: 'Delivered', n: d.delivered, of: d.reattempts_booked },
  ]
  return (
    <ol className="space-y-3.5">
      {steps.map((x) => {
        const share = x.of ? (100 * x.n) / x.of : null
        const known = x.to !== 'Delivered' || d.delivery_known > 0
        return (
          <li key={x.to}>
            <div className="flex flex-wrap items-baseline justify-between gap-x-3 [&>span]:whitespace-nowrap"><span><span className="text-muted">{x.from} →</span> <span className="text-ink font-medium">{x.to}</span></span><span><span className="sign text-ink text-lg">{!known ? 'Not reported' : share === null ? '–' : `${share < 10 ? share.toFixed(1) : Math.round(share)}%`}</span> <span className="text-muted text-sm">{num(x.n)} of {num(x.of)}</span></span></div>
            <div className="relative mt-1.5">
              {known ? <Bar value={share ?? 0} max={100} tone={x.to === 'Contacted' || x.to === 'Replied' ? 'ink' : 'ok'} /> : <span className="hatch block h-2 rounded-r-[4px]" />}
              {x.mark && <span title={x.markLabel} className="bg-ink absolute -top-1 h-4 w-0.5" style={{ left: `${x.mark}%` }} />}
            </div>
            {x.markLabel && <p className="text-muted mt-1 text-xs" style={{ paddingLeft: `${x.mark! - 0}%` }}>{x.markLabel}</p>}
          </li>
        )
      })}
    </ol>
  )
}

const GROUP = { reason: { label: 'Reason', name: (k: string) => REASON[k] ?? k }, language: { label: 'Language', name: (k: string) => LANG[k as keyof typeof LANG] ?? k }, brand: { label: 'Brand', name: (k: string) => k } }
type By = keyof typeof GROUP

function Compare({ d, s }: { d: Overview; s: string }) {
  const [by, setBy] = useState<By>('reason')
  const rows: Breakdown[] = { reason: d.by_reason, language: d.by_language, brand: d.by_brand }[by]
  const most = Math.max(1, ...rows.map((r) => r.total))
  return (
    <Panel className="xl:col-span-3" title="Compare groups" action={<Segmented<By> label="Compare by" value={by} onChange={setBy} items={[{ key: 'reason', label: 'Reason' }, { key: 'language', label: 'Language' }, { key: 'brand', label: 'Brand' }]} />}>
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={`By ${by}`}>
        <table className="w-full min-w-[46rem] table-fixed text-left">
          <colgroup><col className="w-[17%]" /><col className="w-[19%]" /><col /><col /><col /><col className="w-[21%]" /><col /></colgroup>
          <thead className="text-muted text-xs"><tr className="border-line border-b">
            <th className="py-2 pr-3 font-medium">{GROUP[by].label}</th><th className="px-3 py-2 font-medium">Shipments</th>
            {['Replied', 'Resolved', 'Returns'].map((h) => <th key={h} className="px-3 py-2 text-right font-medium">{h}</th>)}
            <th className="px-3 py-2 font-medium">Resolved, of replied</th><th className="py-2 pl-3 text-right font-medium">Median time</th>
          </tr></thead>
          <tbody className="divide-line divide-y">
            {rows.map((r) => (
              <tr key={r.key} className="hover:bg-canvas h-10">
                <th scope="row" className="truncate pr-3 font-medium"><Link to={`/queue?view=all&${by}=${encodeURIComponent(r.key)}${s}`} className="text-ink hover:underline">{GROUP[by].name(r.key)}</Link></th>
                <td className="px-3"><span className="flex items-center gap-2.5"><Bar value={r.total} max={most} /><span className="w-10 text-right">{num(r.total)}</span></span></td>
                {[r.replied, r.fixed, r.returned].map((n, i) => <td key={i} className="px-3 text-right">{num(n)}</td>)}
                <td className="px-3">{r.fix_rate_of_replied === null ? <span className="text-muted text-sm">No replies yet</span> : <span className={cx('flex items-center gap-2.5', r.replied < 30 && 'text-muted')}><span className={cx('block flex-1', r.replied < 30 && 'opacity-50')}><Bar value={r.fix_rate_of_replied} max={100} tone="ok" /></span><span className="w-10 text-right">{Math.round(r.fix_rate_of_replied)}%</span></span>}</td>
                <td className="pl-3 text-right whitespace-nowrap">{minutes(r.median_resolve_min)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.some((r) => r.replied > 0 && r.replied < 30) && <p className="text-muted mt-3 text-sm">Faded rates rest on fewer than 30 replies. Too few to compare.</p>}
    </Panel>
  )
}

export default function Analytics() {
  const [scope, setScope] = useState<Scope>('pilot')
  const { data: d, error, isPending, refetch } = useOverview(scope)
  const s = scope === 'pilot' ? '' : `&scope=${scope}`
  const head = <PageHead title="Analytics" sub={d && <Synthetic n={d.replayed} />}><ScopePicker value={scope} onChange={setScope} /></PageHead>
  if (error && !d) return <>{head}<div className="p-6"><Failed error={error} retry={refetch} /></div></>
  if (isPending) return <>{head}<div className="grid gap-4 p-6 lg:grid-cols-2"><Skeleton className="h-72" /><Skeleton className="h-72" /></div></>
  if (!d.total) return <>{head}<Empty title="Nothing to analyse yet">Numbers appear once shipments are read from the TMS.</Empty></>
  const c = d.cost
  const parts = [
    { key: 'messages', label: `Messages, ${num(c.messages)} × ${inr(c.message_unit_inr)}`, how: 'assumed price', inr: c.message_inr },
    { key: 'llm', label: c.tokens[0] ? `Language model, ${num(c.tokens[0] + c.tokens[1])} tokens` : 'Language model', how: 'measured', inr: c.llm_inr },
    { key: 'calls', label: `Phone calls, ${num(c.calls)}`, how: c.calls ? 'see the provider’s bill' : 'no provider connected', inr: c.calls ? null : 0 },
  ]
  return (
    <>
      {head}
      <div className="grid gap-4 p-4 sm:p-6 xl:grid-cols-3 [&>*]:min-w-0">
        <Panel className="xl:col-span-2" title="Failed deliveries by day" note="Last 8 days, India time">{d.ndr_by_day.length ? <Days days={d.ndr_by_day.slice(-8)} /> : <Empty title="No attempt times recorded" />}</Panel>
        <Panel title="Step by step"><Steps d={d} /></Panel>
        <Panel title="Speed" note="medians">
          <div className="space-y-5">
            <Against label="Failure read to first message" value={d.median_first_contact_min} shown={minutes(d.median_first_contact_min)} target={30} targetLabel="Target 30 min" note={<>{d.contacted_in_30_min !== null && `${d.contacted_in_30_min}% within 30 min`}{d.backlog_first_contact_min != null && <span className="block">From the failed attempt: {minutes(d.backlog_first_contact_min)}</span>}</>} />
            <Against label="First message to first reply" value={d.median_first_reply_min} shown={minutes(d.median_first_reply_min)} max={120} note={`${num(d.replied)} replies`} />
            <Against label="First message to change" value={d.median_resolve_min} shown={minutes(d.median_resolve_min)} target={120} targetLabel="Target 2 h" note={<>{num(d.accepted)} accepted{d.backlog_resolve_min != null && <span className="block">From the failed attempt: {minutes(d.backlog_resolve_min)}</span>}</>} />
          </div>
        </Panel>
        <Panel title="Cost" note={<Tag>Estimate</Tag>} action={<Hint left>Messages at an assumed price per business message, plus model tokens at the configured price. It covers every message, also to people who never replied.</Hint>}>
          <Against label="Per accepted change" value={c.per_fix_inr} shown={c.per_fix_inr === null ? 'None yet' : inr(c.per_fix_inr)} target={c.target_inr} targetLabel={`Limit ${inr(c.target_inr)}`} note="Messages and model only, no desk time" />
          <dl className="divide-line border-line mt-4 divide-y border-t text-sm">
            {parts.map((p) => <div key={p.key} className="flex justify-between gap-3 py-2"><dt>{p.label} <span className="text-muted text-xs">{p.how}</span></dt><dd className="text-ink font-medium">{p.inr === null ? 'Not counted' : inr(p.inr)}</dd></div>)}
            <div className="flex justify-between gap-3 py-2"><dt>Per contacted customer</dt><dd className="text-ink font-medium">{c.per_contact_inr === null ? 'None yet' : inr(c.per_contact_inr)}</dd></div>
            <div className="flex justify-between gap-3 py-2"><dt>Per rescued parcel, delivered</dt><dd className="text-ink text-right font-medium">{d.delivered ? inr(c.total_inr / d.delivered) : 'Not known, the TMS has reported no delivery'}</dd></div>
            <div className="flex justify-between gap-3 py-2"><dt className="flex items-center gap-1.5">Return cost if all {num(d.fixed)} resolved had come back <Hint up>Not a saving. It is avoided only if the parcels are delivered.</Hint></dt><dd className="text-ink font-medium whitespace-nowrap">{inr(c.at_stake_inr[0])} to {inr(c.at_stake_inr[1])}</dd></div>
            <div className="flex justify-between gap-3 py-2"><dt>Confirmed returns, {num(d.rto_confirmed)}</dt><dd className="text-ink font-medium whitespace-nowrap">{inr(c.rto_exposure_inr[0])} to {inr(c.rto_exposure_inr[1])}</dd></div>
          </dl>
        </Panel>
        <Panel title="Why the desk was needed" note={d.reading.turns ? `${num(d.reading.turns)} messages read` : undefined}>
          {d.desk_reasons.length ? <Ranked rows={d.desk_reasons.map((r) => ({ key: r.key, label: r.key, value: r.count, tone: 'warn' }))} /> : <p className="text-muted py-6 text-center">No hand-over yet</p>}
          <p className="text-muted border-line mt-3 border-t pt-3 text-sm">{d.reading.model_calls ? `Language model asked ${num(d.reading.model_calls)} times, failed ${num(d.reading.model_failed)}.${d.reading.model_median_ms === null ? '' : ` It answers in ${num(d.reading.model_median_ms)} ms, 95% within ${num(d.reading.model_p95_ms!)} ms.`} Rules read the rest.` : 'Every message was read by rules. The language model has not been asked.'}</p>
        </Panel>
        <Compare d={d} s={s} />
      </div>
    </>
  )
}
