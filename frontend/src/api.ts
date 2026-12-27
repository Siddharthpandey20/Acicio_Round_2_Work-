import { useQuery } from '@tanstack/react-query'
import type { Dispute, Mode, Proposal } from './studio'

export type Lang = 'en' | 'hi' | 'hinglish' | 'ta'
export type Slot = 'morning' | 'afternoon' | 'evening'
export type Scope = 'pilot' | 'eval' | 'demo' | 'all'

export type Standing = 'desk' | 'unconfirmed' | 'delivered' | 'booked' | 'returned' | 'opted_out' | 'closed' | 'changed' | 'new' | 'no_reply' | 'talking'

export interface Row {
  awb: string
  conversation_id: string
  source: 'ops' | 'eval' | 'replay' | 'demo'
  brand: string
  reason: string
  remark: string
  attempt_no: number
  attempted_at: string | null
  payment_mode: string
  amount: number
  item: string
  city: string
  pincode: string
  name_masked: string
  phone_masked: string
  language: Lang
  language_confirmed: boolean
  state: string
  /** Where it stands. The same word decides the queue tab and every count. */
  status: Standing
  outcomes: string[]
  booking: { date: string; slot: Slot } | null
  takeover: { by: string; at: string; acted?: boolean } | null
  needs_human: { reason: string; action: string; at: string; silent?: boolean } | null
  unread: number
  contacted_at: string | null
  last_customer_at: string | null
  last_message_at: string | null
  resolved_at: string | null
  reminder_sent_at: string | null
  next_reminder_at: string | null
  tms_status: string | null
  next_action: string
  priority: { score: number; level: 'high' | 'medium' | 'low' | 'none'; reasons: { points: number; text: string }[] }
  done: boolean
  /** When the customer wrote the message nobody has answered. */
  waiting_since: string | null
  /** What the last operator left for the next one. */
  desk_note?: { text: string; by: string; at: string } | null
  /** Until then the case waits at the bottom of the desk queue. */
  call_again_at?: string | null
  /** The run as the courier hub moved it, noted by a person. The TMS still shows its own day. */
  hub_booking?: { date: string; slot: Slot; by: string; at: string } | null
  dispute_open: boolean
}

export interface Message {
  id: string
  sender: 'customer' | 'agent' | 'human'
  text: string
  at: string
  by?: string
  on_call?: boolean
}

export interface TimelineEvent {
  id: string
  at: string
  actor: 'customer' | 'agent' | 'human' | 'tms' | 'system'
  type: string
  title: string
  data: Record<string, unknown>
}

/** What was asked of the TMS and what it answered. Fields the TMS did not send are missing. */
export interface Receipt {
  id: string
  awb: string
  kind: string
  status: 'pending' | 'accepted' | 'rejected' | 'superseded'
  requested: { date?: string; slot?: Slot; pincode?: string; city?: string; mode?: string }
  actor: 'agent' | 'human'
  basis: { by: string; at: string; checked: string[]; approved_by?: string } | null
  attempts: number
  created_at: string
  resolved_at: string | null
  error: string | null
  reconciled: boolean
  tms: { http: number | null; replayed: boolean; status?: string; next_attempt?: { date: string; slot: Slot }; payment_mode?: string; opted_out?: boolean } | null
  key_hint: string
  customer_told_at: string | null
}

/** One customer message, from reading it to acting on it. */
export interface Decision {
  at: string
  decided: string
  reason: string
  state: string
  missing?: string[]
  versions?: { agent: string; rules: string; playbook: number }
  read: {
    intents?: string[]
    date?: string
    slot?: Slot
    language?: Lang
    address_fields?: string[]
    source?: 'rules' | 'llm' | 'both'
    why?: string
    note?: string
    model?: { status: string; ms: number; name?: string; tokens?: [number, number]; sure?: number }
  }
  checks: { ok: boolean; text: string; detail?: string }[]
  writes: { kind: string; result: 'accepted' | 'rejected' | 'no_answer' }[]
  on_call?: boolean
  pincode?: { pincode: string; serviceable: boolean }
  rejected?: { title: string; model_read: string[]; model_confidence: number; rules_read: string[] }
}

export interface CallRecord { id: string; line: 'browser' | 'phone'; status: string; at: string; ended_at: string | null; messages: Message[] }

/** `cannot_ring` says why this demo customer may not be called now. */
export interface Trace { state: string; next_action: string; decisions: Decision[]; receipts: Receipt[]; calls: CallRecord[]; cannot_ring: string | null }

export interface Address { line1?: string; landmark?: string; city?: string; pincode?: string }

export interface Shipment extends Row {
  address: Address | null
  pending: { address?: Address; reattempt?: { date?: string; slot?: Slot }; prepaid?: boolean; rto?: string } | null
  messages: Message[]
  timeline: TimelineEvent[]
  decisions: Decision[]
  receipts: Receipt[]
  llm: { calls: number; cost_inr: number }
  opted_out: boolean
  bookable: { date: string; slots: Slot[] }[]
  dispute: Dispute | null
  proposal: Proposal | null
  mode: Mode | 'paused'
  pincode_check: { pincode: string; serviceable: boolean; at: string } | null
}

export interface Breakdown {
  key: string
  total: number
  contacted: number
  replied: number
  fixed: number
  booked: number
  returned: number
  fix_rate_of_replied: number | null
  median_resolve_min: number | null
}

export interface Overview {
  /** Set while the emergency stop is on. */
  stopped?: { by: string | null; at: string | null; note: string } | null
  total: number
  open: number
  not_contacted: number
  contacted: number
  replied: number
  reply_rate: number | null
  waiting_reply: number
  /** Slot booked and nothing left for the desk. */
  fixed: number
  /** Every slot, address or payment change the TMS accepted. */
  accepted: number
  fix_rate_of_contacted: number | null
  fix_rate_of_replied: number | null
  needs_human: number
  needs_human_after_reply: number
  pending_tms: number
  disputes_open: number
  opted_out: number
  reattempts_booked: number
  delivered: number
  delivery_known: number
  rescued_rate: number | null
  /** Booked re-attempts as a share of contacted. Not deliveries. */
  booked_rate?: number | null
  since: string | null
  rto_confirmed: number
  median_resolve_min: number | null
  median_first_contact_min: number | null
  /** The same medians counted from the courier's failed attempt. */
  backlog_first_contact_min?: number | null
  backlog_resolve_min?: number | null
  contacted_in_30_min: number | null
  replayed: number
  median_first_reply_min: number | null
  reading: { turns: number; model_calls: number; model_failed: number; model_median_ms: number | null; model_p95_ms: number | null }
  desk_reasons: { key: string; count: number }[]
  outcomes: { key: string; count: number }[]
  by_language: Breakdown[]
  by_reason: Breakdown[]
  by_brand: Breakdown[]
  ndr_by_day: { date: string; total: number; reasons: Record<string, number> }[]
  cost: {
    llm_inr: number
    tokens: [number, number]
    calls: number
    per_contact_inr: number | null
    messages: number
    message_unit_inr: number
    message_inr: number
    total_inr: number
    per_fix_inr: number | null
    target_inr: number
    rto_cost_inr: [number, number]
    rto_exposure_inr: [number, number]
    at_stake_inr: [number, number]
  }
}

export interface QueuePage {
  rows: Row[]
  total: number
  page: number
  per_page: number
  view: string
  counts: Record<string, number>
  brands: string[]
  owners: string[]
  /** The exact AWB asked for, when it is in another list than the one shown. */
  elsewhere?: { awb: string; source: Row['source'] }[]
}

export interface EvalReport {
  generated_at: string
  dataset: string
  tms: string
  engine: string
  passed: number
  total: number
  by_action: Record<string, [number, number]>
  by_language: Record<string, [number, number]>
  double_bookings: number
  writes_without_idempotency_key: number
  fault_injection: { fail_before_commit: number; commit_then_fail: number }
}

export interface System {
  tms: { connected: boolean; live: boolean; error: string | null; last_full_pass_at: string | null; page: number | null }
  llm: { provider: string | null; model: string | null; verified: boolean; paused: boolean; ok: number; failed: number; last_ok_at: string | null; last_error: string | null; last_error_at: string | null }
  store: string
  eval_report: EvalReport | null
}

export type Hint =
  | { kind: 'confirm'; rto: boolean }
  | { kind: 'address' }
  | {
      kind: 'slot'
      can_prepay: boolean
      can_return: boolean
      days: { date: string; label: string; slots: { key: Slot; label: string }[] }[]
    }

export interface Chat {
  conversation_id: string
  brand: string
  item: string
  amount: number
  payment_mode: string
  awb: string
  language: Lang
  state: string
  with_human: boolean
  waiting_for_team: boolean
  demo: boolean
  opted_out: boolean
  hint: Hint | null
  messages: Message[]
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

// AWS turns a request away when all the account's server slots are busy. It never reached our code, so asking again
// cannot do anything twice. Our own 429 answers carry a `detail` and are shown as they are.
const WAITS = [400, 900, 1800, 3000]
const turnedAway = (res: Response, body: { detail?: unknown } | null) => res.status === 429 && !body?.detail

export async function api<T>(path: string, init?: { method?: string; body?: unknown }): Promise<T> {
  let res: Response, body
  for (let n = 0; ; n++) {
    try {
      res = await fetch(`/api${path}`, {
        method: init?.method ?? (init?.body ? 'POST' : 'GET'),
        headers: {
          ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
          // The session is an HttpOnly cookie. This header only proves the request comes from this page.
          ...(path.startsWith('/ops') ? { 'X-Rescue-Desk': '1' } : {}),
        },
        body: init?.body ? JSON.stringify(init.body) : undefined,
      })
    } catch {
      throw new ApiError(0, 'Cannot reach the server. Check your connection and try again.')
    }
    body = await res.json().catch(() => null)
    if (n === WAITS.length || !turnedAway(res, body)) break
    await new Promise((done) => setTimeout(done, WAITS[n] * (0.75 + Math.random() / 2)))
  }
  if (!res.ok) {
    throw new ApiError(res.status, typeof body?.detail === 'string' ? body.detail : res.status === 429 ? 'The server is busy. Try again in a moment.' : 'Something went wrong. Try again.')
  }
  return body as T
}

/** A number typed into a search. It is sent in the body and never put in the address or in storage. */
export const isNumber = (text: string) => /^\s*\+?[\d\s()-]+$/.test(text) && (text.includes('+') || text.replace(/\D/g, '').length > 6)
export const useCaller = (text: string) => {
  const phone = isNumber(text) ? text.replace(/[^\d+]/g, '') : ''
  return useQuery({
    queryKey: ['caller', phone],
    queryFn: () => api<{ rows: Row[] }>('/ops/shipments/find', { body: { phone } }),
    enabled: phone.replace(/\D/g, '').length >= 10,
    gcTime: 0,
  })
}

export const useSession = () =>
  useQuery({ queryKey: ['session'], queryFn: () => api<{ name: string }>('/ops/session'), retry: false, staleTime: Infinity })

export const useOverview = (scope: Scope) =>
  useQuery({ queryKey: ['overview', scope], queryFn: () => api<Overview>(`/ops/overview?scope=${scope}`), refetchInterval: 10_000 })

export const useSystem = () =>
  useQuery({ queryKey: ['system'], queryFn: () => api<System>('/ops/system'), refetchInterval: 30_000 })

export const useShipment = (awb: string | undefined) =>
  useQuery({
    queryKey: ['shipment', awb],
    queryFn: () => api<Shipment>(`/ops/shipments/${awb}`),
    refetchInterval: 3_000,
    enabled: !!awb,
  })
