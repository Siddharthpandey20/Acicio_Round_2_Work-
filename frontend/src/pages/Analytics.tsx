import { useState } from 'react'
import { useOverview, useSystem, type Breakdown, type Scope } from '../api'
import { LANG, OUTCOME, REASON, day, inr, minutes, num } from '../labels'
import { Bar, Empty, Failed, PageHead, Section, Skeleton, cx } from '../ui'
import { ScopePicker } from './Overview'

function Days({ days }: { days: { date: string; total: number; reasons: Record<string, number> }[] }) {
  const [on, setOn] = useState<number | null>(null)
  const max = Math.max(...days.map((d) => d.total))
  const shown = on === null ? null : days[on]
  return (
    <div>
      <div className="flex h-40 items-end gap-[2px]" onMouseLeave={() => setOn(null)}>
        {days.map((d, i) => (
          <button
            key={d.date} type="button" onMouseEnter={() => setOn(i)} onFocus={() => setOn(i)} onBlur={() => setOn(null)}
            aria-label={`${day(d.date)}: ${d.total} failed deliveries`}
            className="flex h-full max-w-24 flex-1 flex-col items-center justify-end"
          >
            <span className="text-ink mb-1 text-xs">{num(d.total)}</span>
            <span className={cx('w-full max-w-12 rounded-t-[3px] transition-colors', on === i ? 'bg-ink' : 'bg-ink-3')} style={{ height: `${(100 * d.total) / max}%`, minHeight: 2 }} />
          </button>
        ))}
      </div>
      <div className="border-line-2 flex gap-[2px] border-t pt-1.5">{days.map((d) => <span key={d.date} className="text-muted max-w-24 flex-1 text-center text-xs">{day(d.date)}</span>)}</div>
      <p className="text-muted mt-3 min-h-10 text-[0.8125rem]" aria-live="polite">
        {shown ? Object.entries(shown.reasons).sort((a, b) => b[1] - a[1]).map(([k, n]) => `${REASON[k] ?? k} ${num(n)}`).join(' · ') : 'Point at a day to see its reasons.'}
      </p>
    </div>
  )
}

function Table({ rows, name, first }: { rows: Breakdown[]; name: (k: string) => string; first: string }) {
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={`${first} table`}>
      <table className="w-full min-w-[44rem] text-left">
        <thead className="text-muted text-xs"><tr className="border-line border-b">
          <th className="py-2 pr-3 font-medium">{first}</th>
          {['Shipments', 'Contacted', 'Replied', 'Resolved', 'Re-attempt set', 'Returns'].map((h) => <th key={h} className="px-3 py-2 text-right font-medium">{h}</th>)}
          <th className="px-3 py-2 font-medium">Resolved, of replied</th><th className="py-2 pl-3 text-right font-medium">Median to resolve</th>
        </tr></thead>
        <tbody className="divide-line divide-y">
          {rows.map((r) => (
            <tr key={r.key}>
              <th scope="row" className="text-ink py-2 pr-3 font-medium whitespace-nowrap">{name(r.key)}</th>
              {[r.total, r.contacted, r.replied, r.fixed, r.booked, r.returned].map((n, i) => <td key={i} className="px-3 py-2 text-right">{num(n)}</td>)}
              <td className="w-44 px-3 py-2">{r.fix_rate_of_replied === null ? <span className="text-muted">No replies yet</span> : <span className="flex items-center gap-2"><Bar value={r.fix_rate_of_replied} max={100} tone="teal" /><span className="w-12 text-right">{Math.round(r.fix_rate_of_replied)}%</span></span>}</td>
              <td className="py-2 pl-3 text-right whitespace-nowrap">{minutes(r.median_resolve_min)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

const Line = ({ label, value, note, strong }: { label: string; value: string; note?: string; strong?: boolean }) => (
  <div className="flex justify-between gap-6 py-2"><dt>{label}{note && <span className="text-muted block text-xs">{note}</span>}</dt><dd className={cx('text-ink text-right whitespace-nowrap', strong && 'text-lg font-semibold')}>{value}</dd></div>
)

const GOLD: Record<string, string> = {
  reattempt: 'Book the right day and slot', address_update: 'Correct the address', rto: 'Confirm a return', prepaid: 'Switch to prepaid', opt_out: 'Stop on request',
  no_reply: 'One reminder, then the desk', no_promise: 'Refuse discounts', redirect: 'Steer back to delivery', close_politely: 'End abuse politely',
}

function Quality() {
  const { data } = useSystem()
  const r = data?.eval_report
  if (!r) return null
  return (
    <Section className="border-line border-t pt-8" title="Agent quality test" note={`Last run ${new Date(r.generated_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' })}. An offline test, separate from the live numbers above.`}>
      <div className="grid gap-x-10 gap-y-5 lg:grid-cols-[1fr_1.4fr]">
        <div>
          <p className="text-ink text-[1.75rem] leading-none font-semibold">{r.passed} of {r.total}</p>
          <p className="mt-1.5">pilot-pack conversations ended with exactly the expected change in the TMS.</p>
          <dl className="divide-line border-line mt-3 divide-y border-t">
            <Line label="Double bookings" value={String(r.double_bookings)} />
            <Line label="Writes without an idempotency key" value={String(r.writes_without_idempotency_key)} />
            <Line label="Faults injected" value={`${Math.round(r.fault_injection.fail_before_commit * 100)}% + ${Math.round(r.fault_injection.commit_then_fail * 100)}%`} note="Calls that failed, plus writes that went through but answered with an error" />
          </dl>
          <p className="text-muted mt-3 text-[0.8125rem]">Run with {r.engine}, against a {r.tms}. The pilot pack's conversations are templated, so expect real customers to score lower.</p>
        </div>
        <ul className="space-y-2">
          {Object.entries(r.by_action).map(([k, [ok, n]]) => (
            <li key={k} className="grid grid-cols-[11.5rem_1fr_3.5rem] items-center gap-3 max-sm:grid-cols-[1fr_3.5rem]"><span className="text-ink">{GOLD[k] ?? k}</span><span className="max-sm:hidden"><Bar value={ok} max={n} tone="teal" /></span><span className="text-right">{ok}/{n}</span></li>
          ))}
        </ul>
      </div>
    </Section>
  )
}

export default function Analytics() {
  const [scope, setScope] = useState<Scope>('pilot')
  const { data: d, error, isPending, refetch } = useOverview(scope)
  const head = <PageHead title="Analytics" sub="From recorded events. Estimates are labelled."><ScopePicker value={scope} onChange={setScope} /></PageHead>
  if (error && !d) return <>{head}<div className="p-6"><Failed error={error} retry={refetch} /></div></>
  if (isPending) return <>{head}<div className="grid gap-8 p-6 lg:grid-cols-2"><Skeleton className="h-72" /><Skeleton className="h-72" /></div></>
  const demo = d.replayed > 0
  const maxOutcome = Math.max(1, ...d.outcomes.map((o) => o.count))
  const c = d.cost
  return (
    <>
      {head}
      {demo && <p className="bg-amber-soft text-amber px-4 py-2 text-[0.8125rem] sm:px-6">Includes demo data: {num(d.replayed)} shipments have customer demo replies played by a script, sent within seconds. Reply, speed and resolution figures are not a forecast.</p>}
      {d.total > 0 && (
        <dl className="border-line divide-line grid grid-cols-2 border-b max-lg:gap-y-4 max-lg:py-4 sm:grid-cols-3 lg:grid-cols-6 lg:divide-x">
          {([
            ['Failed deliveries', num(d.total), `${num(d.open)} still open`],
            ['Customers who replied', num(d.replied), d.reply_rate === null ? 'None contacted yet' : `${d.reply_rate}% of contacted`],
            ['Resolved', num(d.fixed), d.fix_rate_of_replied === null ? 'No replies yet' : `${d.fix_rate_of_replied}% of replied`],
            ['Returns confirmed', num(d.rto_confirmed), 'Agreed by the customer'],
            ['Handed to the desk', num(d.needs_human), `${num(d.needs_human_after_reply)} after a reply`],
            ['Median to resolve', minutes(d.median_resolve_min), 'From first message'],
          ] as const).map(([k, v, note]) => (
            <div key={k} className="px-4 sm:px-6 lg:px-5 lg:py-4 lg:first:pl-6"><dt className="text-muted text-[0.8125rem]">{k}</dt><dd className="text-ink text-xl leading-snug font-semibold tracking-[-0.01em]">{v}<span className="text-muted block text-xs font-normal tracking-normal">{note}</span></dd></div>
          ))}
        </dl>
      )}
      <div className="grid min-w-0 gap-10 px-4 py-6 sm:px-6 [&>*]:min-w-0">
        {!d.total ? <Empty title="Nothing to analyse yet">Numbers appear once shipments are read from the TMS.</Empty> : (
          <>
            <div className="grid min-w-0 gap-x-12 gap-y-10 [&>*]:min-w-0 xl:grid-cols-2">
              <Section title="Where every shipment stands" note="A booked re-attempt is not a delivery. Deliveries are counted only when the TMS reports them.">
                <ul className="space-y-2">
                  {d.outcomes.map((o) => (
                    <li key={o.key} className="grid grid-cols-[9.5rem_1fr_4rem] items-center gap-3"><span className="text-ink">{OUTCOME[o.key]?.label ?? o.key}</span><Bar value={o.count} max={maxOutcome} tone={OUTCOME[o.key]?.tone} /><span className="text-right">{num(o.count)}</span></li>
                  ))}
                  <li className="border-line grid grid-cols-[9.5rem_1fr_4rem] items-center gap-3 border-t pt-2"><span className="text-ink">Delivered</span><span className="text-muted text-[0.8125rem]">{d.delivered ? 'Reported by the TMS' : 'The TMS has not reported a delivery yet'}</span><span className="text-right">{num(d.delivered)}</span></li>
                </ul>
              </Section>
              <Section title="Failed deliveries by day" note="Day of the failed attempt, India time">{d.ndr_by_day.length ? <Days days={d.ndr_by_day.slice(-8)} /> : <Empty title="No attempt times recorded" />}</Section>
            </div>
            <div className="grid min-w-0 gap-x-12 gap-y-10 [&>*]:min-w-0 xl:grid-cols-2">
              <Section title="Speed" note="Medians, from recorded message and TMS times">
                <dl className="divide-line divide-y">
                  <Line label="NDR read to first message" value={minutes(d.median_first_contact_min)} note={d.contacted_in_30_min === null ? undefined : `${d.contacted_in_30_min}% within 30 minutes`} />
                  <Line label="First message to customer's first reply" value={minutes(d.median_first_reply_min)} note={d.reply_rate === null ? undefined : `${d.reply_rate}% of contacted customers replied. The desk reached about 35% by phone (client figure).`} />
                  <Line label="First message to resolution" value={minutes(d.median_resolve_min)} note="Until the TMS accepted a change. Client target: 2 h" />
                </dl>
              </Section>
              <Section title="Who read the messages, and what reached the desk">
                <dl className="divide-line divide-y">
                  <Line label="Customer messages read" value={num(d.reading.turns)} note={d.reading.model_calls ? `Language model asked for ${num(d.reading.model_calls)}, failed ${num(d.reading.model_failed)} times. Rules answered then.` : 'All read by rules. The language model has not been asked.'} />
                  {d.desk_reasons.map((r) => <Line key={r.key} label={r.key} value={num(r.count)} />)}
                </dl>
              </Section>
            </div>
            <Section title="By failure reason"><Table rows={d.by_reason} first="Reason" name={(k) => REASON[k] ?? k} /></Section>
            <Section title="By language" note="The language the customer writes in. Until they write, it is the one on file or the usual one for their city."><Table rows={d.by_language} first="Language" name={(k) => LANG[k as keyof typeof LANG] ?? k} /></Section>
            <Section title="By brand"><Table rows={d.by_brand} first="Brand" name={(k) => k} /></Section>
            <div className="grid min-w-0 gap-x-12 gap-y-10 [&>*]:min-w-0 xl:grid-cols-2">
              <Section title="What a resolution costs" note="Estimate">
                <dl className="divide-line divide-y">
                  <Line label="Messages sent" value={`${num(c.messages)} × ${inr(c.message_unit_inr)}`} note="Assumed price per business message. Set MESSAGE_COST_INR to your rate." />
                  <Line label="Language model" value={inr(c.llm_inr)} note="Token usage at the configured price" />
                  <Line label="Cost per resolved shipment" value={c.per_fix_inr === null ? 'None yet' : inr(c.per_fix_inr)} note={`All messages, including to people who never replied. Ritu's limit is ${inr(c.target_inr)}.`} strong />
                </dl>
              </Section>
              <Section title="What returns cost" note={`Estimate, at ${inr(c.rto_cost_inr[0])} to ${inr(c.rto_cost_inr[1])} per return (client figure)`}>
                <dl className="divide-line divide-y">
                  <Line label="Returns customers confirmed" value={`${inr(c.rto_exposure_inr[0])} to ${inr(c.rto_exposure_inr[1])}`} note={`${num(d.rto_confirmed)} shipments`} />
                  <Line label="Return cost riding on resolved shipments" value={`${inr(c.at_stake_inr[0])} to ${inr(c.at_stake_inr[1])}`} note={`${num(d.fixed)} shipments. Not a saving: it is only avoided if the parcels are delivered.`} />
                </dl>
              </Section>
            </div>
          </>
        )}
        <Quality />
      </div>
    </>
  )
}
