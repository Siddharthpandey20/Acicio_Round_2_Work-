import { Bot, Check, Lock, X } from 'lucide-react'
import { Decisions } from './insight'
import { HTML_LANG, SLOT, STATE, day } from './labels'
import { WRITE, type SimTrace } from './studio'
import { cx } from './ui'

/** One simulated conversation, step by step: the message, what the model would see, how it was read, checked and answered. */
export function TraceView({ t, checks, open }: { t: SimTrace; checks?: { text: string; ok: boolean }[]; open?: number }) {
  const Said = ({ who, text }: { who: 'customer' | 'agent'; text: string }) => (
    <div className={cx('flex', who === 'agent' && 'justify-end')}><p lang={HTML_LANG[t.language]} className={cx('text-ink max-w-[88%] rounded-lg px-3 py-2 break-words whitespace-pre-line', who === 'agent' ? 'rounded-br-sm bg-[#dde6f2]' : 'border-line bg-card rounded-bl-sm border')}><span className="sr-only">{who === 'agent' ? 'Agent: ' : 'Customer: '}</span>{text}</p></div>
  )
  return (
    <div className="space-y-4">
      {t.opening.map((x, i) => <Said key={i} who="agent" text={x} />)}
      {t.turns.map((x, i) => (
        <div key={i} className="space-y-2.5">
          <Said who="customer" text={x.customer} />
          <details open={i === open} className="border-line-2 ml-1 border-l-2 pl-3">
            <summary className="text-muted hover:text-ink cursor-pointer text-[0.8125rem]">{x.decision ? x.decision.decided : x.replies.length ? 'This version did not record its reasons' : 'Message kept, nobody answered'}<span className="text-faint"> · {x.ms} ms</span></summary>
            <div className="py-2">
              {x.sent_to_model !== null && <p className="mb-2 flex gap-1.5 text-[0.8125rem]"><Lock size={13} className="text-muted mt-0.5 shrink-0" aria-hidden="true" /><span><span className="text-muted">Text a model may see: </span><span className="text-ink">{x.sent_to_model}</span></span></p>}
              {x.decision && <Decisions items={[x.decision]} />}
            </div>
          </details>
          {x.replies.map((r, j) => <Said key={j} who="agent" text={r} />)}
          {!x.replies.length && <p className="text-muted flex items-center justify-end gap-1.5 text-[0.8125rem]"><Bot size={13} /> No reply sent</p>}
        </div>
      ))}
      <div className="border-line border-t pt-3">
        <h2 className="text-ink font-medium">What reached the simulated TMS</h2>
        <p>{t.tms.writes.length ? [...new Set(t.tms.writes)].map((w) => WRITE[w] ?? w).join(', ') : 'Nothing'}{t.tms.next_attempt && `: ${day(t.tms.next_attempt.date)}, ${SLOT[t.tms.next_attempt.slot].toLowerCase()}`}{new Set(t.tms.writes).size < t.tms.writes.length && `. ${t.tms.writes.length} calls with the same key, ${t.tms.bookings === 1 ? 'one booking' : `${t.tms.bookings} bookings`}`}.</p>
        <p className="text-muted text-[0.8125rem]">Ends as: {(STATE[t.state]?.label ?? t.state).toLowerCase()}{t.needs_human && `. Desk: ${t.needs_human.reason}`}{t.model.calls > 0 && `. Model calls: ${t.model.calls}, ₹${t.model.cost_inr}`}</p>
        {!!checks?.length && <ul className="mt-2 space-y-0.5">{checks.map((c) => <li key={c.text} className="flex gap-1.5">{c.ok ? <Check size={15} className="text-teal mt-0.5 shrink-0" aria-label="Passed" /> : <X size={15} className="text-red mt-0.5 shrink-0" aria-label="Failed" />}{c.text}</li>)}</ul>}
      </div>
    </div>
  )
}
