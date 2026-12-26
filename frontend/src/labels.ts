import type { Lang, Slot } from './api'

export const REASON: Record<string, string> = {
  CUSTOMER_NOT_REACHABLE: 'Not reachable',
  ADDRESS_ISSUE: 'Address issue',
  FUTURE_DELIVERY_REQUESTED: 'Asked for later',
  CUSTOMER_REFUSED: 'Refused',
  COD_NOT_READY: 'Cash not ready',
}

export type Tone = 'neutral' | 'ink' | 'teal' | 'amber' | 'red'

export const STATE: Record<string, { label: string; tone: Tone }> = {
  NEW: { label: 'Not contacted', tone: 'neutral' },
  WAITING_FOR_CUSTOMER: { label: 'Waiting for reply', tone: 'neutral' },
  COLLECTING_SLOT: { label: 'Choosing a slot', tone: 'ink' },
  COLLECTING_ADDRESS: { label: 'Needs address', tone: 'ink' },
  COLLECTING_LANDMARK: { label: 'Needs landmark', tone: 'ink' },
  CONFIRMING_ACTION: { label: 'Awaiting yes', tone: 'ink' },
  ACTION_PENDING: { label: 'TMS not confirmed', tone: 'amber' },
  RESOLVED: { label: 'Resolved', tone: 'teal' },
  HUMAN_TAKEOVER: { label: 'With operator', tone: 'amber' },
  REFUSED: { label: 'Returning', tone: 'red' },
  OPTED_OUT: { label: 'Opted out', tone: 'neutral' },
  CLOSED: { label: 'Closed', tone: 'neutral' },
}

export const OUTCOME: Record<string, { label: string; tone: Tone }> = {
  REATTEMPT_SCHEDULED: { label: 'Re-attempt booked', tone: 'teal' },
  ADDRESS_UPDATED: { label: 'Address updated', tone: 'teal' },
  PREPAID_REQUESTED: { label: 'Switched to prepaid', tone: 'teal' },
  RTO_CONFIRMED: { label: 'Return confirmed', tone: 'red' },
  WITH_DESK: { label: 'With the desk', tone: 'amber' },
  AWAITING_REPLY: { label: 'No reply yet', tone: 'neutral' },
  IN_PROGRESS: { label: 'In conversation', tone: 'ink' },
  NOT_CONTACTED: { label: 'Not contacted', tone: 'neutral' },
  OPTED_OUT: { label: 'Opted out', tone: 'neutral' },
  CLOSED_NO_ACTION: { label: 'Closed, no change', tone: 'neutral' },
}

export const LANG: Record<Lang, string> = { en: 'English', hi: 'Hindi', hinglish: 'Hinglish', ta: 'Tamil' }
export const HTML_LANG: Record<Lang, string> = { en: 'en-IN', hi: 'hi', hinglish: 'hi-Latn', ta: 'ta' }
export const SLOT: Record<Slot, string> = { morning: 'Morning', afternoon: 'Afternoon', evening: 'Evening' }
export const ACTION: Record<string, string> = {
  reattempt: 'Re-attempt',
  address: 'Address update',
  prepaid: 'Switch to prepaid',
  rto: 'Return to origin',
  opt_out: 'Opt-out',
}

export const FIELD: Record<string, string> = { line1: 'house and street', landmark: 'landmark', pincode: 'pincode', bad_pincode: 'an invalid pincode' }
export const INTENT: Record<string, string> = {
  opt_out: 'stop messages', refuse: 'does not want it', not_ordered: 'did not order it', address: 'gives an address', change_address: 'address is wrong',
  reattempt: 'new delivery time', prepaid: 'pay online', keep_cash: 'stay on cash', paid_claim: 'says they paid', human: 'wants a person', promise: 'wants a discount or refund',
  abuse: 'angry', off_topic: 'off topic', status: 'asks about the order', amount: 'asks the amount', identity: 'asks who we are', wants: 'wants the parcel',
  no_cash: 'has no cash', yes: 'yes', no: 'no', thanks: 'thanks', greeting: 'hello', hesitate: 'not sure', complaint: 'complaint', question: 'asks a question', call_first: 'call before coming',
  time_off: 'that time does not suit', exchange: 'wants an exchange', unclear: 'unclear',
  maybe_stop: 'may want no messages', torn: 'keep or return is unclear',
}
export const TMS_STATUS: Record<string, string> = {
  NDR: 'NDR open', REATTEMPT_SCHEDULED: 'Re-attempt scheduled', RTO_CONFIRMED: 'Return confirmed', DELIVERED: 'Delivered',
}
export const MODEL_STATUS: Record<string, string> = {
  timeout: 'took too long', rate_limited: 'was over its rate limit', unavailable: 'was not available', refused_key: 'refused the key', invalid: 'gave an answer that failed validation', paused: 'is paused after failures',
}

export const num = (n: number) => n.toLocaleString('en-IN')
export const inr = (n: number) => `₹${n.toLocaleString('en-IN', { maximumFractionDigits: 2 })}`
export const pct = (n: number | null) => (n === null ? 'No data' : `${n}%`)

export function ago(iso: string | null): string {
  if (!iso) return 'Unknown'
  const min = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 60_000))
  if (min < 1) return 'just now'
  if (min < 60) return `${min}m`
  if (min < 48 * 60) return `${Math.floor(min / 60)}h ${min % 60}m`
  return `${Math.floor(min / 1440)}d ${Math.floor((min % 1440) / 60)}h`
}

export const since = (iso: string | null) => `${ago(iso)} ago`.replace('just now ago', 'just now')

export function minutes(n: number | null): string {
  if (n === null) return 'No data'
  if (n < 1) return 'Under 1 min'
  if (n < 90) return `${Math.round(n)} min`
  return `${(n / 60).toFixed(1)} h`
}

const IST = { timeZone: 'Asia/Kolkata' } as const
export const clock = (iso: string) => new Date(iso).toLocaleTimeString('en-IN', { ...IST, hour: 'numeric', minute: '2-digit' })
export const dateTime = (iso: string) =>
  new Date(iso).toLocaleString('en-IN', { ...IST, day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })
export const day = (d: string) =>
  new Date(`${d}T12:00:00+05:30`).toLocaleDateString('en-IN', { ...IST, weekday: 'short', day: 'numeric', month: 'short' })
