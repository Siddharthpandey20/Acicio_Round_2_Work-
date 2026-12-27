import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api, useSession, type Shipment } from './api'
import { TMS_STATUS } from './labels'
import { useToast } from './ui'

/** `quiet` leaves the error to the caller, who shows it where the work was typed. */
export type Run = (path: string, body?: object, done?: string, quiet?: boolean) => Promise<unknown>

/** Text that is not sent yet. It stays in this tab, for this operator, through a reload and a trip to the queue. */
export function useDraft(what: string): [string, (text: string) => void] {
  const key = `draft:${useSession().data?.name}:${what}`
  const [text, setText] = useState(() => sessionStorage.getItem(key) ?? '')
  return [text, (t) => { setText(t); if (t) sessionStorage.setItem(key, t); else sessionStorage.removeItem(key) }]
}

/** Everything an operator can do to one shipment, with the TMS answer said in words. */
export function useActions(awb: string) {
  const queries = useQueryClient()
  const toast = useToast()
  const m = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: object }) =>
      api<Shipment | { shipment: Shipment; result: string; message: string }>(`/ops/shipments/${awb}/${path}`, { method: 'POST', body: body ?? {} }),
    onSuccess: (res) => {
      queries.setQueryData(['shipment', awb], 'shipment' in res ? res.shipment : res)
      queries.invalidateQueries({ queryKey: ['queue'] })
      queries.invalidateQueries({ queryKey: ['overview'] })
    },
  })
  const run: Run = async (path, body, done, quiet) => {
    try {
      const res = await m.mutateAsync({ path, body })
      if ('result' in res) {
        if (res.result === 'accepted') toast(done ?? 'TMS accepted the change')
        else if (res.result === 'uncertain') toast('The TMS has not confirmed yet. It will be retried automatically with the same key.', 'info')
        else if (res.result === 'conflict') toast('Not sent. A different re-attempt is already booked, and a second one would double-book the courier.', 'error')
        else toast(`The TMS refused: ${res.message}`, 'error')
      } else if (done) toast(done)
      return res
    } catch (e) {
      if (!quiet) toast((e as Error).message, 'error')
      throw e
    }
  }
  return { run, busy: m.isPending }
}

/** The feed's own report first, then the status in the latest answer to a change of ours. */
export function tmsStatus(s: Shipment) {
  if (s.tms_status?.toUpperCase() === 'CLOSED' && s.booking) return 'NDR closed, re-attempt booked'
  const status = s.tms_status ?? s.receipts.find((r) => r.tms?.status)?.tms?.status ?? 'NDR'
  return TMS_STATUS[status.toUpperCase()] ?? status[0].toUpperCase() + status.slice(1).toLowerCase().replaceAll('_', ' ')
}
