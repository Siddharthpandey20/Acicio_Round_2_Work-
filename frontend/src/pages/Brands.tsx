import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api, type Brand, type Lang } from '../api'
import { LANG } from '../labels'
import { Button, Empty, Failed, PageHead, Section, Skeleton, cx, useToast } from '../ui'

const ACTIONS: { key: keyof Brand['actions']; label: string; off: string }[] = [
  { key: 'reattempt', label: 'Book a new delivery slot', off: 'Slot requests go to the desk' },
  { key: 'address', label: 'Correct the address', off: 'Address changes go to the desk' },
  { key: 'prepaid', label: 'Switch cash orders to prepaid', off: 'Agent offers cash delivery only' },
  { key: 'rto', label: 'Confirm returns', off: 'Returns go to the desk for approval' },
]

function Form({ brand }: { brand: Brand }) {
  const [b, setB] = useState(brand)
  const queries = useQueryClient()
  const toast = useToast()
  const dirty = JSON.stringify(b) !== JSON.stringify(brand)
  const save = useMutation({
    mutationFn: () => api<Brand>(`/ops/brands/${encodeURIComponent(b.name)}`, { method: 'PUT', body: b }),
    onSuccess: () => { toast(`${b.name} rules saved`); queries.invalidateQueries({ queryKey: ['brands'] }) },
    onError: (e) => toast(e.message, 'error'),
  })
  const toggleLang = (l: Lang) => setB({ ...b, languages: b.languages.includes(l) ? b.languages.filter((x) => x !== l) : [...b.languages, l] })
  return (
    <form className="space-y-6" onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
      <fieldset><legend className="text-ink mb-2 font-medium">What the agent may do</legend>
        <div className="space-y-2.5">{ACTIONS.map((a) => (
          <label key={a.key} className="flex cursor-pointer items-start gap-2.5"><input type="checkbox" className="accent-teal mt-0.5 size-4" checked={b.actions[a.key]} onChange={(e) => setB({ ...b, actions: { ...b.actions, [a.key]: e.target.checked } })} />
            <span className="text-ink">{a.label}{!b.actions[a.key] && <span className="text-muted block text-[0.8125rem]">{a.off}</span>}</span></label>
        ))}</div>
      </fieldset>
      <fieldset><legend className="text-ink mb-2 font-medium">Languages</legend>
        <div className="flex flex-wrap gap-x-5 gap-y-2">{(Object.keys(LANG) as Lang[]).map((l) => (
          <label key={l} className="flex cursor-pointer items-center gap-2"><input type="checkbox" className="accent-teal size-4" checked={b.languages.includes(l)} disabled={b.languages.length === 1 && b.languages[0] === l} onChange={() => toggleLang(l)} />{LANG[l]}</label>
        ))}</div>
      </fieldset>
      <fieldset><legend className="text-ink mb-2 font-medium">Greeting</legend>
        <div className="flex flex-wrap gap-x-5 gap-y-2">{([['formal', 'Neutral: “Hello, …”'], ['warm', 'By first name: “Hello Asha, …”']] as const).map(([k, l]) => (
          <label key={k} className="flex cursor-pointer items-center gap-2"><input type="radio" name="tone" className="accent-teal size-4" checked={b.tone === k} onChange={() => setB({ ...b, tone: k })} />{l}</label>
        ))}</div>
      </fieldset>
      <label className="block max-w-72"><span className="text-ink mb-1 block font-medium">Send the reminder after</span>
        <select className="field" value={b.reminder_minutes} onChange={(e) => setB({ ...b, reminder_minutes: Number(e.target.value) })}>
          {[30, 60, 120, 240, 480, 1440].map((m) => <option key={m} value={m}>{m < 60 ? `${m} minutes` : m === 60 ? '1 hour' : `${m / 60} hours`}</option>)}
        </select>
        <span className="text-muted mt-1 block text-[0.8125rem]">One reminder only. After the same wait again, the desk gets it. Applies to customers contacted from now on.</span>
      </label>
      <p className="border-line text-muted border-t pt-4">Fixed for every brand: no discounts, refunds or free delivery are ever offered, STOP is final, and the customer must say yes before anything changes.</p>
      <div className="flex gap-2"><Button type="submit" variant="primary" disabled={!dirty} busy={save.isPending}>Save rules</Button>{dirty && <Button variant="ghost" onClick={() => setB(brand)}>Undo changes</Button>}</div>
    </form>
  )
}

export default function Brands() {
  const { data, error, isPending, refetch } = useQuery({ queryKey: ['brands'], queryFn: () => api<{ brands: Brand[] }>('/ops/brands') })
  const [name, setName] = useState<string | null>(null)
  const current = data?.brands.find((b) => b.name === name) ?? data?.brands[0]
  return (
    <>
      <PageHead title="Brand rules" sub="What the agent may do for each brand's customers." />
      {error && !data ? <Failed error={error} retry={refetch} /> : isPending ? <Skeleton className="h-96" /> : !current ? <Section title="No brands yet"><Empty title="Brands appear with their first shipment" /></Section> : (
        <div className="grid items-start gap-5 md:grid-cols-[14rem_minmax(0,40rem)]">
          <ul className="flex gap-1 overflow-x-auto md:flex-col">{data!.brands.map((b) => (
            <li key={b.name}><button type="button" aria-current={b.name === current.name} onClick={() => setName(b.name)} className={cx('w-full rounded-md px-3 py-2 text-left whitespace-nowrap', b.name === current.name ? 'bg-ink font-medium text-white' : 'hover:bg-paper-2')}>{b.name}</button></li>
          ))}</ul>
          <Section title={current.name}><div className="pt-2"><Form key={JSON.stringify(current)} brand={current} /></div></Section>
        </div>
      )}
    </>
  )
}
