import { Check, CircleAlert, Clock3, X } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Decision, Receipt } from './api'
import { ACTION, FIELD, INTENT, LANG, MODEL_STATUS, SLOT, dateTime, day } from './labels'
import { Tag, cx } from './ui'

const Row = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className="grid grid-cols-[6.5rem_minmax(0,1fr)] gap-3 py-1"><dt className="text-muted">{label}</dt><dd className="text-ink break-words">{children}</dd></div>
)
const upper = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

export function readBy(r: Decision['read']): string {
  const failed = r.model && r.model.status !== 'ok'
  if (failed) return `Rules. The language model ${MODEL_STATUS[r.model!.status] ?? 'did not answer'}.`
  if (r.source === 'both') return 'Rules, checked by the language model'
  if (r.source === 'llm') return 'Language model, then checked by rules'
  return 'Rules'
}

/** "Not tomorrow, Monday" is a new time, not a no. */
export const intents = (r: Decision['read']): string[] =>
  (r.intents ?? []).filter((i) => i !== 'no' || !r.intents!.includes('reattempt')).map((i) => INTENT[i] ?? i)

export function extracted(r: Decision['read']): string[] {
  return [...(r.date ? [day(r.date)] : []), ...(r.slot ? [SLOT[r.slot].toLowerCase()] : []), ...(r.address_fields ?? []).map((f) => FIELD[f] ?? f)]
}

/** One entry per customer message: what was understood, what was checked, what was done and why. */
export function Decisions({ items }: { items: Decision[] }) {
  if (!items.length) return <p className="text-muted py-6 text-center">The agent decides when the customer writes. Nothing yet.</p>
  return (
    <ol className="divide-line divide-y">
      {items.map((d) => {
        const found = extracted(d.read)
        return (
          <li key={d.at} className="py-4 first:pt-0 last:pb-0">
            <div className="flex items-baseline justify-between gap-3">
              <h3 className="text-ink font-semibold">{d.decided}</h3>
              <span className="text-muted shrink-0 text-xs">{dateTime(d.at)}</span>
            </div>
            <p className="text-muted mb-1.5">{d.reason}.</p>
            <dl className="text-[0.8125rem]">
              <Row label="Intent">{upper(intents(d.read).join(', ')) || 'Not understood'}</Row>
              <Row label="Extracted">{found.length ? upper(found.join(', ')) : <span className="text-muted">No day, slot or address</span>}{d.read.language && <span className="text-muted"> · wrote in {LANG[d.read.language]}</span>}</Row>
              {!!d.missing?.length && <Row label="Still missing">{upper(d.missing.join(', '))}</Row>}
              {!!d.checks.length && (
                <Row label="Checked">
                  {d.checks.map((c, i) => (
                    <span key={i} className="flex gap-1.5">{c.ok ? <Check size={14} className="text-teal mt-0.5 shrink-0" aria-label="Passed" /> : <X size={14} className="text-red mt-0.5 shrink-0" aria-label="Failed" />}<span>{c.text}{!c.ok && c.detail && `: ${c.detail.toLowerCase()}`}</span></span>
                  ))}
                </Row>
              )}
              {d.rejected && <Row label="Stopped"><span className="text-red font-medium">{d.rejected.title}</span><span className="text-muted block">The model answered “{d.rejected.model_read.map((i) => INTENT[i] ?? i).join(', ')}”, {Math.round(d.rejected.model_confidence * 100)}% sure. The rules read “{d.rejected.rules_read.map((i) => INTENT[i] ?? i).join(', ')}”. A model's yes alone never changes a shipment.</span></Row>}
              <Row label="TMS">
                {d.writes.length ? d.writes.map((w, i) => (
                  <span key={i} className={cx('block', w.result === 'rejected' && 'text-red', w.result === 'no_answer' && 'text-amber')}>{ACTION[w.kind] ?? w.kind} {{ accepted: 'accepted', rejected: 'rejected', no_answer: 'sent, not confirmed yet' }[w.result]}</span>
                )) : <span className="text-muted">Nothing written</span>}
              </Row>
              <Row label="Read by">
                {readBy(d.read)}
                {(d.read.note || d.read.why) && <span className="text-muted block">{d.read.note} {d.read.why && `Model's reason: ${d.read.why}`}</span>}
              </Row>
            </dl>
          </li>
        )
      })}
    </ol>
  )
}

const STATUS = {
  accepted: <Tag tone="teal"><Check size={12} /> Accepted by TMS</Tag>,
  rejected: <Tag tone="red"><CircleAlert size={12} /> Rejected by TMS</Tag>,
  pending: <Tag tone="amber"><Clock3 size={12} /> Not confirmed</Tag>,
  superseded: <Tag>Dropped, newer NDR</Tag>,
}
const slotText = (r: { date?: string; slot?: keyof typeof SLOT }) => [r.date && day(r.date), r.slot && SLOT[r.slot].toLowerCase()].filter(Boolean).join(', ')

/** A record of each change sent to the TMS. Only shows what the TMS itself returned. */
export function Receipts({ items }: { items: Receipt[] }) {
  if (!items.length) return <p className="text-muted py-6 text-center">No change has been sent to the TMS for this shipment.</p>
  return (
    <ul className="space-y-3">
      {items.map((r) => {
        const asked = r.kind === 'reattempt' ? slotText(r.requested) : r.kind === 'address' ? `${r.requested.city ?? ''} ${r.requested.pincode ?? ''}`.trim() : null
        const answer = r.tms && [r.tms.status && `Status ${r.tms.status}`, r.tms.next_attempt && `next attempt ${slotText(r.tms.next_attempt)}`, r.kind === 'prepaid' && r.tms.payment_mode && `payment ${r.tms.payment_mode}`, r.kind === 'opt_out' && r.tms.opted_out && 'customer opted out'].filter(Boolean).join(', ')
        return (
          <li key={r.id} className="border-line rounded-md border">
            <div className="border-line flex items-center justify-between gap-2 border-b px-3 py-2"><h3 className="text-ink font-semibold">{ACTION[r.kind]}</h3>{STATUS[r.status]}</div>
            <dl className="px-3 py-1.5 text-[0.8125rem]">
              <Row label="AWB"><span className="font-mono">{r.awb}</span></Row>
              {asked && <Row label="Requested">{asked}</Row>}
              {r.basis && <Row label="Agreed by">{r.basis.by === 'customer' ? 'Customer, in chat' : r.basis.by}<span className="text-muted"> · {dateTime(r.basis.at)}{r.basis.approved_by && `. Approved by ${r.basis.approved_by}`}</span></Row>}
              {!!r.basis?.checked.length && <Row label="Checked first">{r.basis.checked.map((c) => <span key={c} className="flex gap-1.5"><Check size={14} className="text-teal mt-0.5 shrink-0" aria-hidden="true" />{c}</span>)}</Row>}
              <Row label="TMS answered">
                {r.status === 'pending' ? <span className="text-amber">Nothing clear yet. Retrying with the same key.</span> : r.status === 'superseded' ? 'Not sent again' : r.error ? <span className="text-red">{r.error}</span> : answer || 'Accepted, no details returned'}
                {r.resolved_at && <span className="text-muted"> · {dateTime(r.resolved_at)}</span>}
                {r.reconciled && <span className="text-muted block">The response was lost. We read the shipment back and the change was already there.</span>}
              </Row>
              <Row label="Sent once"><span className="font-mono">…{r.key_hint}</span><span className="text-muted"> · {r.attempts} {r.attempts === 1 ? 'try' : 'tries, one key'}{r.tms?.replayed && ', TMS recognised the repeat'}</span></Row>
              {r.status === 'accepted' && r.kind !== 'opt_out' && <Row label="Customer told">{r.customer_told_at ? dateTime(r.customer_told_at) : <span className="text-muted">{r.actor === 'human' ? 'Made by the desk. Tell them in the chat.' : 'Not yet'}</span>}</Row>}
            </dl>
          </li>
        )
      })}
    </ul>
  )
}
