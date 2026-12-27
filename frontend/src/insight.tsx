import { Check, MapPin, ShieldAlert, X } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Decision, Receipt } from './api'
import { ACTION, FIELD, INTENT, LANG, MODEL_STATUS, SLOT, clock, dateTime, day, num } from './labels'
import { slotText } from './parts'
import { More, Tag, cx } from './ui'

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

export const Chips = ({ read }: { read: Decision['read'] }) => {
  const said = intents(read)
  const found = extracted(read)
  return (
    <span className="flex flex-wrap gap-1 text-xs">
      {said.length ? said.map((x) => <span key={x} className="bg-info-soft text-info rounded px-1.5 py-0.5">{x}</span>) : <span className="bg-canvas-2 text-body rounded px-1.5 py-0.5">not understood</span>}
      {found.map((x) => <span key={x} className="border-line-2 text-ink rounded border px-1.5 py-px">{x}</span>)}
    </span>
  )
}

const RESULT = { accepted: ['accepted', 'text-ok'], rejected: ['rejected', 'text-bad'], no_answer: ['sent, not confirmed yet', 'text-warn'] } as const
const Row = ({ label, children }: { label: string; children: ReactNode }) => <div className="grid grid-cols-[5.5rem_minmax(0,1fr)] gap-3 py-1"><dt className="text-muted">{label}</dt><dd className="text-ink break-words">{children}</dd></div>

/** One entry per customer message: what was understood and what was done. The checks open on demand. */
export function Decisions({ items }: { items: Decision[] }) {
  if (!items.length) return <p className="text-muted py-8 text-center">No decision yet. The agent decides when the customer writes.</p>
  return (
    <ol className="divide-line divide-y">
      {items.map((d) => {
        const passed = d.checks.filter((c) => c.ok).length
        return (
          <li key={d.at} className="py-4 first:pt-0 last:pb-0">
            <div className="flex items-baseline justify-between gap-3"><h3 className="font-semibold">{d.decided}{d.on_call && <span className="ml-2 align-middle"><Tag>On the call</Tag></span>}</h3><time className="text-muted shrink-0 text-xs">{clock(d.at)}</time></div>
            <p className="text-muted text-sm">{d.reason}</p>
            <div className="mt-2"><Chips read={d.read} /></div>
            {d.pincode && <p className={cx('mt-2 flex items-start gap-1.5 text-sm font-medium', d.pincode.serviceable ? 'text-ok' : 'text-bad')}><MapPin size={14} className="mt-0.5 shrink-0" aria-hidden="true" />Pincode {d.pincode.pincode} checked with the TMS: {d.pincode.serviceable ? 'serviceable' : 'not serviceable'}</p>}
            {d.rejected && (
              <div className="bg-bad-soft mt-2.5 rounded-md px-3 py-2 text-sm">
                <p className="text-bad flex gap-1.5 font-medium"><ShieldAlert size={15} className="mt-0.5 shrink-0" aria-hidden="true" />{d.rejected.title}</p>
                <p className="text-ink mt-1">Model: “{d.rejected.model_read.map((i) => INTENT[i] ?? i).join(', ')}”, {Math.round(d.rejected.model_confidence * 100)}% sure. Rules: “{d.rejected.rules_read.map((i) => INTENT[i] ?? i).join(', ')}”. A model's yes alone never changes a shipment.</p>
              </div>
            )}
            {d.writes.map((w, i) => <p key={i} className={cx('mt-2 text-sm font-medium', RESULT[w.result][1])}>TMS: {(ACTION[w.kind] ?? w.kind).toLowerCase()} {RESULT[w.result][0]}</p>)}
            <More className="mt-2" label={d.checks.length ? `${passed} of ${d.checks.length} checks passed` : 'How it was read'}>
              <dl className="text-sm">
                {!!d.checks.length && <Row label="Checked">{d.checks.map((c, i) => <span key={i} className="flex gap-1.5">{c.ok ? <Check size={14} className="text-ok mt-0.5 shrink-0" aria-label="Passed" /> : <X size={14} className="text-bad mt-0.5 shrink-0" aria-label="Failed" />}<span>{c.text}{!c.ok && c.detail && `: ${c.detail.toLowerCase()}`}</span></span>)}</Row>}
                {!!d.missing?.length && <Row label="Missing">{upper(d.missing.join(', '))}</Row>}
                {d.read.language && <Row label="Language">{LANG[d.read.language]}</Row>}
                <Row label="Read by">{readBy(d.read)}{(d.read.note || d.read.why) && <span className="text-muted block">{d.read.note} {d.read.why && `Model's reason: ${d.read.why}`}</span>}</Row>
                {d.read.model?.name && <Row label="Model">{[d.read.model.name, `${d.read.model.ms} ms`, d.read.model.tokens && `${num(d.read.model.tokens[0] + d.read.model.tokens[1])} tokens`, d.read.model.sure !== undefined && `${Math.round(d.read.model.sure * 100)}% sure`].filter(Boolean).join(', ')}</Row>}
                {d.versions && <Row label="Versions">Agent {d.versions.agent}, rules {d.versions.rules}, playbook v{d.versions.playbook}</Row>}
                {!d.writes.length && <Row label="TMS">Nothing written</Row>}
              </dl>
            </More>
          </li>
        )
      })}
    </ol>
  )
}

const STATUS = { accepted: <Tag tone="ok"><Check size={12} /> Accepted by TMS</Tag>, rejected: <Tag tone="bad">Rejected by TMS</Tag>, pending: <Tag tone="warn">Not confirmed</Tag>, superseded: <Tag>Dropped, newer NDR</Tag> }

/** What was asked of the TMS and what it returned. Nothing on it is inferred. */
export function Receipts({ items }: { items: Receipt[] }) {
  if (!items.length) return <p className="text-muted py-8 text-center">Nothing has been sent to the TMS.</p>
  return (
    <ul className="space-y-4">
      {items.map((r) => {
        const asked = r.kind === 'reattempt' ? slotText(r.requested) : r.kind === 'address' ? `${r.requested.city ?? ''} ${r.requested.pincode ?? ''}`.trim() : null
        const answer = r.tms && [r.tms.status && `status ${r.tms.status}`, r.tms.next_attempt && `next attempt ${slotText(r.tms.next_attempt)}`, r.kind === 'prepaid' && r.tms.payment_mode && `payment ${r.tms.payment_mode}`, r.kind === 'opt_out' && r.tms.opted_out && 'customer opted out'].filter(Boolean).join(', ')
        const steps: { label: string; at: string | null; note?: ReactNode; tone?: string }[] = [
          ...(r.basis ? [{ label: r.basis.by === 'customer' ? 'Customer agreed' : `${r.basis.by} decided`, at: r.basis.at, note: r.basis.approved_by && `Approved by ${r.basis.approved_by}` }] : []),
          { label: 'Sent to the TMS', at: r.created_at, note: `${r.attempts} ${r.attempts === 1 ? 'try' : 'tries, one key'}${r.tms?.replayed ? ', the TMS recognised the repeat' : ''}` },
          r.status === 'pending' ? { label: 'No clear answer yet', at: null, note: 'Retrying with the same key', tone: 'warn' }
            : r.status === 'superseded' ? { label: 'Not sent again', at: r.resolved_at, note: 'A newer failed attempt replaced it' }
              : { label: r.status === 'accepted' ? 'TMS accepted' : 'TMS refused', at: r.resolved_at, note: <>{r.error ?? upper(answer || 'no details returned')}{r.reconciled && '. The response was lost, so we read the shipment back and the change was there'}</>, tone: r.status === 'accepted' ? 'ok' : 'bad' },
          ...(r.status === 'accepted' && r.kind !== 'opt_out' ? [{ label: r.customer_told_at ? 'Customer told' : 'Customer not told yet', at: r.customer_told_at, note: !r.customer_told_at && r.actor === 'human' && 'Made by the desk. Tell them in the chat.' }] : []),
        ]
        return (
          <li key={r.id} className="border-line-2 overflow-hidden rounded-lg border">
            <div className="bg-canvas px-4 pt-3 pb-2.5">
              <div className="flex items-center justify-between gap-2"><span className="text-muted text-sm">{ACTION[r.kind]}</span>{STATUS[r.status]}</div>
              <h3 className="sign mt-1 text-xl">{asked || ACTION[r.kind]}</h3>
            </div>
            <div aria-hidden="true" className="border-line-2 border-t border-dashed" />
            <ol className="px-4 py-3 text-sm">
              {steps.map((s, i) => (
                <li key={s.label} className="relative grid grid-cols-[0.75rem_minmax(0,1fr)_auto] gap-x-3 pb-3 last:pb-0">
                  {i < steps.length - 1 && <span aria-hidden="true" className="bg-line-2 absolute top-2 bottom-[-0.35rem] left-[5px] w-0.5" />}
                  <span aria-hidden="true" className={cx('relative z-10 mt-1 size-3 rounded-full border-2', s.tone === 'ok' ? 'border-ok-mark bg-ok-mark' : s.tone === 'bad' ? 'border-bad-mark bg-bad-mark' : s.tone === 'warn' ? 'border-warn-mark bg-card' : s.at ? 'border-ink-3 bg-ink-3' : 'border-line-2 bg-card')} />
                  <span><span className="text-ink font-medium">{s.label}</span>{s.note && <span className="text-muted block">{s.note}</span>}</span>
                  <time className="text-muted text-xs leading-5">{s.at && dateTime(s.at)}</time>
                </li>
              ))}
            </ol>
            <div className="border-line text-muted flex flex-wrap justify-between gap-x-4 border-t px-4 py-2 font-mono text-xs"><span>{r.awb}</span><span title="Idempotency key, last characters">key …{r.key_hint}</span></div>
            {!!r.basis?.checked.length && <More className="border-line border-t px-4 py-2" label={`${r.basis.checked.length} checks before sending`}><ul className="text-sm">{r.basis.checked.map((c) => <li key={c} className="flex gap-1.5"><Check size={14} className="text-ok mt-0.5 shrink-0" aria-hidden="true" />{c}</li>)}</ul></More>}
          </li>
        )
      })}
    </ul>
  )
}
