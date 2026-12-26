import { useQuery } from '@tanstack/react-query'

export type Lang = 'en' | 'hi' | 'hinglish' | 'ta'
export type Slot = 'morning' | 'afternoon' | 'evening'
export type Scope = 'pilot' | 'eval' | 'all'

export interface Row {
  awb: string
  conversation_id: string
  source: 'ops' | 'eval' | 'replay'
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
  outcomes: string[]
  booking: { date: string; slot: Slot } | null
  takeover: { by: string; at: string } | null
  needs_human: { reason: string; action: string; at: string } | null
  unread: number
  contacted_at: string | null
  last_customer_at: string | null
  last_message_at: string | null
  resolved_at: string | null
  reminder_sent_at: string | null
  next_reminder_at: string | null
  tms_status: string | null
  next_action: string
  priority: { score: number; level: 'high' | 'medium' | 'low' | 'none'; reasons: string[] }
  done: boolean
}

export interface Message {
  id: string
  sender: 'customer' | 'agent' | 'human'
  text: string
  at: string
  by?: string
}

export interface TimelineEvent {
  id: string
  at: string
  actor: 'customer' | 'agent' | 'human' | 'tms' | 'system'
  type: string
  title: string
  data: Record<string, unknown>
}

export interface TmsAction {
  id: string
  kind: string
  summary: string
  status: 'pending' | 'accepted' | 'rejected'
  actor: string
  attempts: number
  created_at: string
  resolved_at: string | null
  error: string | null
  reconciled: boolean
  key_hint: string
}

export interface Address { line1?: string; landmark?: string; city?: string; pincode?: string }

export interface Shipment extends Row {
  address: Address | null
  pending: { address?: Address; reattempt?: { date?: string; slot?: Slot }; prepaid?: boolean; rto?: string } | null
  messages: Message[]
  timeline: TimelineEvent[]
  actions: TmsAction[]
  llm: { calls: number; cost_inr: number }
  opted_out: boolean
  bookable: { date: string; slots: Slot[] }[]
}

export interface Breakdown {
  key: string
  total: number
  contacted: number
  replied: number
  fixed: number
  returned: number
  fix_rate_of_replied: number | null
  median_resolve_min: number | null
}

export interface Overview {
  total: number
  open: number
  not_contacted: number
  contacted: number
  replied: number
  reply_rate: number | null
  waiting_reply: number
  fixed: number
  fix_rate_of_contacted: number | null
  fix_rate_of_replied: number | null
  needs_human: number
  needs_human_after_reply: number
  pending_tms: number
  opted_out: number
  reattempts_booked: number
  delivered: number
  delivery_known: number
  rto_confirmed: number
  median_resolve_min: number | null
  median_first_contact_min: number | null
  contacted_in_30_min: number | null
  replayed: number
  outcomes: { key: string; count: number }[]
  by_language: Breakdown[]
  by_reason: Breakdown[]
  by_brand: Breakdown[]
  ndr_by_day: { date: string; total: number; reasons: Record<string, number> }[]
  cost: {
    llm_inr: number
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
  counts: Record<string, number>
  brands: string[]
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
  llm: { provider: string | null; model: string | null }
  store: string
  eval_report: EvalReport | null
}

export interface Brand {
  name: string
  tone: 'warm' | 'formal'
  actions: Record<'reattempt' | 'address' | 'prepaid' | 'rto', boolean>
  languages: Lang[]
  reminder_minutes: number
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
  opted_out: boolean
  hint: Hint | null
  messages: Message[]
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

const PASS = 'rescue.passcode'
const NAME = 'rescue.operator'
export const passcode = {
  get: () => sessionStorage.getItem(PASS) ?? '',
  set: (v: string) => sessionStorage.setItem(PASS, v),
}
export const operator = {
  get: () => localStorage.getItem(NAME) || 'Desk 1',
  set: (v: string) => localStorage.setItem(NAME, v),
}

export async function api<T>(path: string, init?: { method?: string; body?: unknown }): Promise<T> {
  let res: Response
  try {
    res = await fetch(`/api${path}`, {
      method: init?.method ?? (init?.body ? 'POST' : 'GET'),
      headers: {
        ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
        ...(path.startsWith('/ops') && passcode.get() ? { 'X-Ops-Passcode': encodeURI(passcode.get()) } : {}),
      },
      body: init?.body ? JSON.stringify(init.body) : undefined,
    })
  } catch {
    throw new ApiError(0, 'Cannot reach the server. Check your connection and try again.')
  }
  const body = await res.json().catch(() => null)
  if (!res.ok) {
    throw new ApiError(res.status, typeof body?.detail === 'string' ? body.detail : 'Something went wrong. Try again.')
  }
  return body as T
}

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
