import { useMutation, useQueryClient } from '@tanstack/react-query'
import { api, type Shipment } from './api'
import { TMS_STATUS } from './labels'
import { useToast } from './ui'

export type Run = (path: string, body?: object, done?: string) => Promise<unknown>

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
  const run: Run = async (path, body, done) => {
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
      toast((e as Error).message, 'error')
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
