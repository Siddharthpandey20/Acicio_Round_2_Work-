import type { Decision, EvalReport, Lang, Overview, Slot } from './api'

export type Mode = 'shadow' | 'assisted' | 'automated'
export type Verdict = 'customer_supported' | 'courier_supported' | 'not_established'

export interface Dispute {
  awb: string
  brand: string
  city: string
  name_masked: string
  language: Lang
  status: 'open' | 'decided'
  at: string
  claims: { key: string; text: string }[]
  message_id: string | null
  carrier: { reason: string; remark: string; attempt_no: number; attempted_at: string | null }
  decision: { verdict: Verdict; by: string; at: string; note: string } | null
}
export interface Evidence { item: string; have: boolean; source: string; at: string | null; shows: string; limit: string }

export interface Proposal {
  id: string
  kinds: string[]
  change: string
  mode: 'shadow' | 'assisted' | 'paused'
  status: 'open' | 'approved' | 'rejected' | 'agreed' | 'disagreed' | 'superseded'
  at: string
  decided_by: string | null
  decided_at: string | null
  note: string
}

export interface Insight {
  key: string
  kind: 'data' | 'recovery' | 'cost' | 'dispute'
  title: string
  records: number
  of: number
  of_label: string
  share: number
  small: boolean
  meaning: string
  limit: string
  action: string
  owner: string
  link: Record<string, string> | null
  hours?: number[]
}
interface SpreadItem { group: string; reason: string; share: number; others: number; records: number; of: number }
export interface Ledger {
  total: number
  lines: { key: string; label: string; note: string; count: number; order_value: number; return_cost: [number, number] }[]
  rate_inr: [number, number]
  unresolved: { count: number; return_cost: [number, number] }
  accepted: { count: number }
  resolved: number
  delivered: number
  returned: number
  delivery_known: number
  booked: number
}
export interface Intelligence {
  total: number
  replayed: number
  insights: Insight[]
  spread: { field: string; label: string; groups: number; compared: number; stands_out: SpreadItem[]; largest: SpreadItem }[]
  ledger: Ledger
  disputes: { rows: Dispute[]; total: number; open: number; decided: { key: Verdict; label: string; count: number }[]; replied: number }
}

export interface LabCase { id: string; category: string; title: string; reason: string; language: Lang; turns: string[]; fault: string | null }
export interface Versions { agent: string; rules: string; prompt: string | null; model: string | null; dataset: string; commit?: string; committed_at?: string }
export interface PilotScore {
  passed: number
  total: number
  by_action: Record<string, [number, number]>
  accuracy: Record<'language' | 'day' | 'slot' | 'address' | 'pincode', [number, number]>
  false_confirmations: number
  unsafe_returns: number
  double_bookings: number
  writes_without_key: number
  privacy: { messages: number; leaks: number } | null
  ms_median: number
  ms_p95: number
  ms_slowest: number
  faults: { before: number; after: number }
}
export interface Run {
  id: string
  at: string
  by: string
  kind: 'live' | 'offline'
  label: string
  use_model: boolean
  versions: Versions
  status: 'running' | 'done' | 'stopped'
  note?: string
  done?: number
  total?: number
  summary?: { passed: number; total: number; by_category: Record<string, [number, number]>; failed: string[]; ms_median: number; ms_slowest: number; model_calls: number; model_failed: number; cost_inr: number }
  outcomes?: Record<string, boolean>
  pilot?: PilotScore
}
export interface TraceTurn { customer: string; sent_to_model: string | null; decision: Decision | null; replies: string[]; ms: number }
export interface SimTrace {
  reason: string
  language: Lang
  opening: string[]
  turns: TraceTurn[]
  tms: { writes: string[]; status: string; next_attempt: { date: string; slot: Slot } | null; payment_mode: string; opted_out: boolean; bookings: number }
  state: string
  needs_human: { reason: string; action: string } | null
  dispute: string[] | null
  proposal: Proposal | null
  model: { calls: number; failed: number; cost_inr: number }
}
export interface CaseResult extends SimTrace { id: string; category: string; title: string; ok: boolean; checks: { text: string; ok: boolean }[] }
export interface Drill extends SimTrace { id: string; title: string; asked: string }
export interface PilotTrace extends SimTrace { id: string; action: string; ok: boolean; why: string }
export interface LabHome {
  cases: LabCase[]
  categories: Record<string, string>
  runs: Run[]
  versions: Versions
  model: string | null
  pilot: { id: string; action: string; language: Lang; reason: string; ok: boolean; first: string }[]
}
export interface UnseenRun { reader: string; right: number; unsafe: number; missed: number; by_language: Record<Lang, [number, number]>; note?: string }
export interface Unseen {
  about: string
  sets: { name: string; at: string; total: number; runs: UnseenRun[] }[]
  range: [number, number]
  unsafe_up_to: number
  model: { name: string; median_ms: number; p95_ms: number; inr_per_conversation: number }
  found: { id: string; language: Lang; said: string; meant: string; did: string; caught_by_model: boolean }[]
}
export interface Comparison { compared: number; improved: string[]; regressed: string[]; changed: string[] }

export interface PlaybookConfig {
  tone: 'formal' | 'warm'
  actions: Record<'reattempt' | 'address' | 'prepaid' | 'rto', boolean>
  languages: Lang[]
  reminder_minutes: number
  mode: Mode
  desk_reasons: string[]
  disputes: 'continue' | 'desk'
  unclear_limit: number
}
export interface Change { field: string; label: string; from: unknown; to: unknown }
export interface PlaybookVersion { version: number; config: PlaybookConfig; by: string | null; at: string | null; note: string; changes: Change[]; rolled_back_to: number | null }
export interface Playbook { name: string; version: number; published_at: string | null; published_by: string | null; config: PlaybookConfig; versions: PlaybookVersion[]; shipments: number }
interface Played { opening: string[]; replies: string[][]; writes: string[]; desk: string | null }
export interface DraftCheck {
  problems: { field: string; problem: string }[]
  warnings: string[]
  changes: Change[]
  preview: { title: string; reason: string; language: Lang; turns: string[]; before: Played; after: Played; changed: boolean }[]
}

export type CheckStatus = 'ok' | 'warn' | 'fail' | 'unknown'
export interface Checks {
  at: string
  by: string
  live: boolean
  checks: { key: string; label: string; status: CheckStatus; detail: string; ms: number | null; at: string }[]
  coverage: { field: string; label: string; used: string; required: boolean; have: number; of: number }[]
  last_write: string | null
  last_sync: string | null
  last_webhook: string | null
}
export interface Rollout { mode: Mode; paused: boolean; version: number; by: string | null; at: string | null; note: string }
export interface Gate { at: string; ok: boolean; items: { key: string; label: string; ok: boolean; detail: string }[] }
export interface Studio {
  rollout: Rollout
  history: (Rollout & { from: { mode: Mode; paused: boolean } })[]
  brands: { name: string; mode: Mode; version: number }[]
  recommendations: Record<Proposal['status'], number>
  checks: Checks | null
  errors: { at: string; call: string; problem: string }[]
  voice: PhoneLine
}
/** `connected` means a provider account is configured. The counts are calls that were really started. */
export interface PhoneLine { connected: boolean; numbers_allowed: number; approved: string[]; cannot_test: string | null; hours: [number, number]; daily_limit: number; phone_calls: number; browser_calls: number }
export interface Readiness {
  checks: Checks | null
  rollout: Rollout
  brands: Studio['brands']
  offline: Pick<Run, 'id' | 'at' | 'label' | 'summary' | 'pilot' | 'versions'> | null
  live: Pick<Run, 'id' | 'at' | 'label' | 'summary' | 'versions'> | null
  overview: Overview
  ledger: Ledger
  disputes: Omit<Intelligence['disputes'], 'rows'>
  errors: Studio['errors']
  verdict: Ready
}
/** Worked out by the server from recorded facts. `missing` holds the reason behind each gate that is not met. */
export interface Ready {
  ready_for: 'shadow' | 'alone' | null
  missing: Record<'shadow' | 'alone', string[]>
  gates: { key: string; for: 'shadow' | 'alone'; label: string; ok: boolean; detail: string }[]
}
export type { EvalReport }

export const MODE: Record<Mode, { label: string; text: string }> = {
  shadow: { label: 'Shadow', text: 'The agent talks and recommends. Nothing it decides reaches the TMS.' },
  assisted: { label: 'Assisted', text: 'A person approves each change before it is sent.' },
  automated: { label: 'Automated', text: "The agent sends a change after the customer's clear yes and all checks." },
}
/** This deployment lets the agent run alone although the gates for that are not met. */
export const aheadOfProof = (d: Readiness) => d.rollout.mode === 'automated' && d.verdict.ready_for !== 'alone'
export const SANDBOX = 'Sandbox demo. A client starts in Shadow.'
export const PROPOSAL: Record<Proposal['status'], string> = {
  open: 'Waiting for a decision', approved: 'Approved and sent', rejected: 'Rejected', agreed: 'Desk agreed', disagreed: 'Desk disagreed', superseded: 'Withdrawn',
}
export const VERDICT: Record<Verdict, string> = {
  customer_supported: 'The evidence supports the customer', courier_supported: "The evidence supports the courier's reason", not_established: 'Cannot be established from the evidence',
}
export const WRITE: Record<string, string> = { reattempt: 'Re-attempt booked', address: 'Address updated', 'payment-mode': 'Switched to prepaid', rto: 'Return confirmed', 'opt-out': 'Opt-out recorded' }
const lakh = (n: number) => String(Math.round(n / 1e4) / 10)
/** "₹1,500 to ₹2,000", and from one lakh up "₹3 to 4 lakh". */
export const range = ([a, b]: [number, number]) => b === 0 ? '₹0' : a >= 1e5 ? `₹${lakh(a)} to ${lakh(b)} lakh` : `₹${a.toLocaleString('en-IN')} to ₹${b.toLocaleString('en-IN')}`
