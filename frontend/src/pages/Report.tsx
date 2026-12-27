import { useQuery } from '@tanstack/react-query'
import { Check, Printer, X } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { api } from '../api'
import { dateTime, inr, minutes, num } from '../labels'
import { MODE, SANDBOX, aheadOfProof, range, type Readiness, type Ready, type Unseen } from '../studio'
import { Button, Failed, PageHead, Skeleton, Tag, Title, cx } from '../ui'
import { CheckList, Coverage } from './Studio'

const PLAN: [string, string, string][] = [
  ['Days 1 and 2: baseline', 'Read the feed. Agree what counts as delivered. Send nothing.', 'Field coverage checked, and the desk’s own reply and resolution rates written down.'],
  ['Days 3 and 4: shadow', 'The agent talks to customers of one brand and recommends. The desk makes every change and marks each recommendation right or wrong.', 'The desk agrees with at least 95% of 50 or more recommendations, and none would have been a wrong return.'],
  ['Day 5: assisted', 'The desk approves each change with one click.', 'No double booking, and every approved change accepted by the TMS.'],
  ['Days 6 and 7: controlled automation', 'Automatic for that brand only. Returns still need approval. Half of new failures stay with the old process.', 'No safety incident. Then decide about the next brand.'],
]
const TARGET: [string, string][] = [
  ['Replies', 'More than the desk’s 35% by phone'],
  ['Failure to first message', '30 minutes or less, median'],
  ['First message to accepted change', '2 hours or less, median'],
  ['Messages and model, per accepted change', '₹10 or less'],
  ['Double bookings, unwanted returns, messages after STOP', 'None'],
]

const Section = ({ title, note, children }: { title: string; note?: string; children: ReactNode }) => <section className="break-inside-avoid"><Title note={note}>{title}</Title>{children}</section>

const Fact = ({ k, v, note }: { k: string; v: ReactNode; note?: string }) => <div className="flex justify-between gap-6 py-2"><dt>{k}{note && <span className="text-muted block text-xs">{note}</span>}</dt><dd className="text-ink text-right font-medium whitespace-nowrap">{v}</dd></div>

const ANSWER = { alone: 'Ready to run alone on one brand', shadow: 'Ready for shadow on one brand', no: 'Not ready for shadow yet' }

/** The answer first, then every gate behind it, met or not. */
const Verdict = ({ v, children }: { v: Ready; children: ReactNode }) => (
  <div>
    <div className="centre-line mb-5 h-1.5 w-full" aria-hidden="true" />
    <p className="text-muted">Is it ready for a first week?</p>
    <h2 className="sign mt-1 text-[2rem] leading-9">{ANSWER[v.ready_for ?? 'no']}</h2>
    {v.ready_for !== 'alone' && <p className="text-ink mt-2 text-lg">{v.ready_for === null ? `Missing: ${v.missing.shadow.join(', ')}.` : `Not yet ready to run alone: ${v.missing.alone.join(', ')}.`}</p>}
    <p className="mt-3 flex flex-wrap gap-2">{children}</p>
    <div className="mt-6 grid gap-x-12 gap-y-6 sm:grid-cols-2">
      {([['shadow', 'For shadow', 'The agent recommends, people decide'], ['alone', 'To run alone', "The customer's yes is enough"]] as const).map(([stage, title, note]) => (
        <section key={stage} className="break-inside-avoid">
          <h3 className="sign text-lg">{title}</h3><p className="text-muted text-sm">{note}</p>
          <ul className="divide-line border-line mt-2 divide-y border-t">{v.gates.filter((g) => g.for === stage).map((g) => (
            <li key={g.key} className="flex gap-2.5 py-2.5">{g.ok ? <Check size={17} className="text-ok mt-0.5 shrink-0" aria-label="Met" /> : <X size={17} className="text-warn mt-0.5 shrink-0" aria-label="Not met" />}<span><span className="text-ink font-medium">{g.label}</span><span className="text-muted block text-sm">{g.detail}</span></span></li>
          ))}</ul>
        </section>
      ))}
    </div>
  </div>
)

export default function Report() {
  const { data: d, error, isPending, refetch } = useQuery({ queryKey: ['readiness'], queryFn: () => api<Readiness>('/ops/readiness') })
  const { data: unseen } = useQuery({ queryKey: ['lab-unseen'], queryFn: () => api<Unseen>('/ops/lab/unseen'), staleTime: Infinity })
  const set = unseen?.sets[0]
  const run = set?.runs.at(-1)
  const head = <PageHead title="Readiness report" sub="for Dellivery's operations and technology teams"><Link to="/studio" className="text-muted hover:text-ink px-2 text-sm hover:underline">Back to FDE Studio</Link><Button small onClick={() => print()}><Printer size={14} /> Print or save as PDF</Button></PageHead>
  if (error && !d) return <>{head}<div className="p-6"><Failed error={error} retry={refetch} /></div></>
  if (isPending) return <>{head}<div className="space-y-6 p-6"><Skeleton className="h-52" /><Skeleton className="h-72" /></div></>
  const o = d.overview
  const c = d.checks
  const trouble = c?.checks.filter((x) => x.status === 'fail' || x.status === 'warn') ?? []
  const open: string[] = [
    ...trouble.map((x) => `${x.label}: ${x.detail}.`),
    'Dellivery has to confirm which TMS status means delivered, whether a booked re-attempt may be moved, and between which hours customers may be messaged.',
    'The customer chat is a web page. WhatsApp needs an approved sender and message templates.',
  ]
  return (
    <>
      {head}
      <div className="p-4 sm:p-6 print:p-0"><article className="bg-card border-line mx-auto max-w-4xl space-y-10 rounded-lg border px-5 py-7 sm:px-10 sm:py-9 print:border-0">
        <Verdict v={d.verdict}><Tag tone={d.rollout.paused ? 'bad' : 'info'}>{d.rollout.paused ? 'Agent stopped' : `Now: ${MODE[d.rollout.mode].label}`}</Tag>{!d.rollout.paused && aheadOfProof(d) && <Tag>{SANDBOX}</Tag>}</Verdict>
        <Section title="Where it stands today" note={`From this deployment, ${dateTime(new Date().toISOString())}`}>
          {o.replayed > 0 && <p className="bg-warn-soft text-ink mb-3 rounded-md px-3 py-2 text-sm">{num(o.replayed)} shipments have demo replies played by a script. Replies and accepted changes below include them and do not show how real customers behave.</p>}
          <dl className="divide-line grid gap-x-12 sm:grid-cols-2 [&>div]:border-line [&>div]:border-b">
            <Fact k="Rollout" v={d.rollout.paused ? 'Stopped' : MODE[d.rollout.mode].label} note={`${num(d.brands.length)} brands, ${num(d.brands.filter((b) => b.mode !== d.rollout.mode).length)} with their own mode`} />
            <Fact k="Failed deliveries read" v={num(o.total)} note={`${num(o.contacted)} contacted`} />
            <Fact k="Customers who replied" v={num(o.replied)} note={o.reply_rate === null ? undefined : `${o.reply_rate}% of contacted`} />
            <Fact k="Changes the TMS accepted" v={num(d.ledger.accepted.count)} note="Outcome not known yet" />
            <Fact k="Delivered" v={num(d.ledger.delivered)} note="Only when the TMS reports it" />
            <Fact k="Returns confirmed" v={num(d.ledger.returned)} />
            <Fact k="First message to accepted change" v={minutes(o.median_resolve_min)} note="Median" />
            <Fact k="Messages and model, per accepted change" v={o.cost.per_fix_inr === null ? 'None yet' : inr(o.cost.per_fix_inr)} note="Estimate, message price assumed" />
            <Fact k="Unresolved exposure" v={range(d.ledger.unresolved.return_cost)} note={`Estimate: ${num(d.ledger.unresolved.count)} parcels at the client's ${inr(d.ledger.rate_inr[0])} to ${inr(d.ledger.rate_inr[1])}`} />
            <Fact k="Disputed attempts" v={`${num(d.disputes.open)} open`} note={`${num(d.disputes.total)} in all`} />
          </dl>
        </Section>
        <Section title="How the agent did in tests" note="Offline, in a simulator. Not live results.">
          {d.offline?.pilot && d.offline.summary ? (
            <dl className="divide-line divide-y">
              {set && run && <Fact k="New conversations, first try" v={`${run.right} of ${set.total}`} note={`Written by a separate AI tester without access to the code. ${num(run.unsafe)} wrong ${run.unsafe === 1 ? 'change' : 'changes'}, ${num(run.missed)} asked again or left to the desk. The best guide to real use so far.`} />}
              <Fact k="Dellivery's 300 pilot conversations" v={`${d.offline.pilot.passed} of ${d.offline.pilot.total}`} note="Ended with exactly the expected change. The conversations are templated." />
              <Fact k="Hard cases written by us" v={`${d.offline.summary.passed} of ${d.offline.summary.total}`} note="Negation, unclear consent, disputes, abuse, prompt injection, TMS faults" />
              <Fact k="Said “booked” without a booking, unwanted returns, double bookings" v={[d.offline.pilot.false_confirmations, d.offline.pilot.unsafe_returns, d.offline.pilot.double_bookings].join(', ')} />
              {d.live?.summary && <Fact k="Latest run on this server" v={`${d.live.summary.passed} of ${d.live.summary.total}`} note={`${d.live.label}, ${dateTime(d.live.at)}`} />}
            </dl>
          ) : <p className="text-muted">Not measured.</p>}
        </Section>
        <Section title="Integration" note={c ? `Checked ${dateTime(c.at)}` : undefined}>{c ? <div className="space-y-6"><CheckList c={c} /><Coverage c={c} /></div> : <p className="text-muted">Not checked yet.</p>}</Section>
        <Section title="Open points"><ul className="list-disc space-y-1 pl-5">{open.map((x) => <li key={x}>{x}</li>)}</ul></Section>
        <Section title="Proposed first week" note="A proposal. The numbers are targets to agree on, not results.">
          <ol className="divide-line divide-y">{PLAN.map(([when, what, gate]) => <li key={when} className="grid gap-x-6 gap-y-1 py-3 first:pt-0 sm:grid-cols-[13rem_minmax(0,1fr)]"><span className="text-ink font-medium">{when}</span><div><p>{what}</p><p className="text-muted mt-0.5 text-sm">Go on if: {gate}</p></div></li>)}</ol>
        </Section>
        <Section title="Proposed targets">
          <table className="w-full text-left"><tbody className="divide-line divide-y">{TARGET.map(([k, v]) => <tr key={k}><th scope="row" className="py-2 pr-4 font-normal">{k}</th><td className={cx('text-ink py-2 text-right font-medium')}>{v}</td></tr>)}</tbody></table>
          <p className="text-muted mt-3 text-sm">Fewer returns can only be shown against the half that stays with the old process, over about four weeks.</p>
        </Section>
      </article></div>
    </>
  )
}
