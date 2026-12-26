import { Bot, Check, Lock, X } from 'lucide-react'
import { Decisions } from './insight'
import { HTML_LANG, SLOT, STATE, day } from './labels'
import { WRITE, type SimTrace } from './studio'
import { cx } from './ui'

/** Chat bubbles, the same everywhere: customer left, our side right. */
export const Said = ({ who, lang, children }: { who: 'customer' | 'agent' | 'human'; lang?: string; children: string }) => (
  <p lang={lang} className={cx('text-ink w-fit max-w-[88%] rounded-lg px-3 py-2 break-words whitespace-pre-line', who === 'customer' ? 'border-line-2 bg-card rounded-bl-[3px] border' : cx('ml-auto rounded-br-[3px]', who === 'human' ? 'bg-warn-soft' : 'bg-canvas-2'))}>
    <span className="sr-only">{who === 'customer' ? 'Customer: ' : who === 'human' ? 'Desk: ' : 'Agent: '}</span>{children}
  </p>
)

/** One simulated conversation: the message, what a model would see, how it was read, checked and answered. */
export function TraceView({ t, checks, open }: { t: SimTrace; checks?: { text: string; ok: boolean }[]; open?: number }) {
  const lang = HTML_LANG[t.language]
  return (
    <div className="space-y-4">
      {!!checks?.length && (
        <ul className="bg-canvas space-y-1 rounded-md px-3 py-2.5 text-sm">{checks.map((c) => <li key={c.text} className="text-ink flex gap-1.5">{c.ok ? <Check size={15} className="text-ok mt-0.5 shrink-0" aria-label="Passed" /> : <X size={15} className="text-bad mt-0.5 shrink-0" aria-label="Failed" />}{c.text}</li>)}</ul>
      )}
      {t.opening.map((x, i) => <Said key={i} who="agent" lang={lang}>{x}</Said>)}
      {t.turns.map((x, i) => (
        <div key={i} className="space-y-2.5">
          <Said who="customer" lang={lang}>{x.customer}</Said>
          <details open={i === open} className="border-line-2 border-l-2 pl-3">
            <summary className="text-muted hover:text-ink text-sm"><span className="underline decoration-dotted underline-offset-3">{x.decision ? x.decision.decided : x.replies.length ? 'This version did not record its reasons' : 'Message kept, nobody answered'}</span> · {x.ms} ms</summary>
            <div className="py-2">
              {x.sent_to_model !== null && <p className="mb-3 flex gap-1.5 text-sm"><Lock size={13} className="text-muted mt-0.5 shrink-0" aria-hidden="true" /><span><span className="text-muted">Text a model may see: </span><span className="text-ink">{x.sent_to_model}</span></span></p>}
              {x.decision && <Decisions items={[x.decision]} />}
            </div>
          </details>
          {x.replies.map((r, j) => <Said key={j} who="agent" lang={lang}>{r}</Said>)}
          {!x.replies.length && <p className="text-muted flex items-center justify-end gap-1.5 text-sm"><Bot size={13} /> No reply sent</p>}
        </div>
      ))}
      <dl className="border-line grid gap-x-6 gap-y-1 border-t pt-3 text-sm sm:grid-cols-[auto_1fr]">
        <dt className="text-muted">Simulated TMS</dt><dd className="text-ink font-medium">{t.tms.writes.length ? [...new Set(t.tms.writes)].map((w) => WRITE[w] ?? w).join(', ') : 'Nothing written'}{t.tms.next_attempt && `: ${day(t.tms.next_attempt.date)}, ${SLOT[t.tms.next_attempt.slot].toLowerCase()}`}{new Set(t.tms.writes).size < t.tms.writes.length && `. ${t.tms.writes.length} calls with the same key, ${t.tms.bookings === 1 ? 'one booking' : `${t.tms.bookings} bookings`}`}</dd>
        <dt className="text-muted">Ends as</dt><dd className="text-ink">{STATE[t.state]?.label ?? t.state}{t.needs_human && `. Desk: ${t.needs_human.reason}`}</dd>
        {t.model.calls > 0 && <><dt className="text-muted">Model</dt><dd className="text-ink">{t.model.calls} {t.model.calls === 1 ? 'call' : 'calls'}, ₹{t.model.cost_inr}</dd></>}
      </dl>
    </div>
  )
}
