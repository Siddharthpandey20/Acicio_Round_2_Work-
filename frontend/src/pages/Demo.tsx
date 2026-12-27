import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, PhoneCall, RotateCcw } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { api, type Chat, type Lang, type Trace } from '../api'
import { CallEntry, CallPanel, REHEARSAL } from '../call'
import { Decisions, Receipts } from '../insight'
import { LANG } from '../labels'
import { Button, Tabs, Wordmark, buttonClass, cx } from '../ui'
import { ChatPanel } from './Chat'

const SCENES: { reason: string; title: string; courier: string; say: string[] }[] = [
  { reason: 'CUSTOMER_NOT_REACHABLE', title: 'Nobody at the door', courier: 'Phone switched off, no answer at door', say: ['kal nahi, parso shaam ko aana', 'Sunday morning please', 'give me 20% off and I will take it'] },
  { reason: 'ADDRESS_ISSUE', title: 'Wrong address', courier: 'House number missing', say: ['Flat 4, Rose Villa, near City Mall, 560034', 'गली 3, मकान 21, हनुमान मंदिर के पास, 800016', 'My pincode is 999999'] },
  { reason: 'COD_NOT_READY', title: 'Cash not ready', courier: 'COD amount not ready', say: ['Cash nahi hai, UPI chalega?', 'I already paid', 'பணம் இல்லை, நாளை மாலை வாங்க'] },
  { reason: 'CUSTOMER_REFUSED', title: 'Refused', courier: 'Customer refused at the door', say: ['I never ordered this', 'வேண்டாம், திருப்பி அனுப்புங்கள்', "Don't cancel it, come in the evening"] },
  { reason: 'FUTURE_DELIVERY_REQUESTED', title: 'Come another day', courier: 'Asked for a later delivery', say: ['நாளை மறுநாள் காலை', 'next week', 'STOP'] },
]

/** Public. A test parcel from the TMS sandbox, seen from both sides. */
export default function Demo() {
  const [reason, setReason] = useState(SCENES[0].reason)
  const [language, setLanguage] = useState<Lang>('hinglish')
  const [id, setId] = useState<string | null>(null)
  const [tab, setTab] = useState<'decisions' | 'receipts'>('decisions')
  const queries = useQueryClient()
  const chat = useRef<HTMLDivElement>(null)
  useEffect(() => { document.title = 'Live demo · Dellivery Rescue Desk' }, [])
  const scene = SCENES.find((s) => s.reason === reason)!
  const start = useMutation({
    mutationFn: () => api<{ conversation_id: string }>('/chat/demo', { body: { reason, language } }),
    onSuccess: (r) => { setCall(null); ring.reset(); say.reset(); setId(r.conversation_id); requestAnimationFrame(() => chat.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })) },
  })
  const say = useMutation({
    mutationFn: (text: string) => api<Chat>(`/chat/${id}/messages`, { body: { text } }),
    onSuccess: (d) => { queries.setQueryData(['chat', id], d); queries.invalidateQueries({ queryKey: ['trace', id] }) },
  })
  const { data: trace } = useQuery({ queryKey: ['trace', id], queryFn: () => api<Trace>(`/chat/${id}/trace`), enabled: !!id, refetchInterval: 4_000 })
  const { data: talk } = useQuery({ queryKey: ['chat', id], queryFn: () => api<Chat>(`/chat/${id}`), enabled: !!id })
  const [call, setCall] = useState<string | null>(null)
  const refresh = () => { queries.invalidateQueries({ queryKey: ['chat', id] }); queries.invalidateQueries({ queryKey: ['trace', id] }) }
  const ring = useMutation({
    mutationFn: () => api<{ call_id: string }>(`/voice/browser/${id}/ring`, { method: 'POST' }),
    onSuccess: (r) => { setCall(r.call_id); refresh(); requestAnimationFrame(() => chat.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })) },
    onError: refresh,
  })
  const blocked = call ? null : ring.error?.message ?? trace?.cannot_ring
  const silent = (
    <div>
      <Button className="h-10 w-full" busy={ring.isPending} disabled={!trace || !!trace.cannot_ring || !!call || say.isPending} onClick={() => ring.mutate()}><PhoneCall size={15} /> What if nobody replies?</Button>
      <p className="text-muted mt-1.5 text-sm" role={ring.error ? 'alert' : undefined}>{blocked ? `${blocked}.` : `One reminder, then one call. ${REHEARSAL}.`}</p>
    </div>
  )
  const written = trace?.receipts.filter((r) => r.status === 'accepted').length ?? 0

  return (
    <div className="bg-canvas flex min-h-dvh flex-col lg:h-dvh">
      <header className="on-ink bg-ink flex flex-wrap items-center justify-between gap-x-6 gap-y-2 px-4 py-3 text-white sm:px-6">
        <Link to="/"><Wordmark light size={26} /></Link>
        <span className="order-last text-sm text-white/75 max-md:w-full md:order-none">Synthetic customer and parcel, real TMS sandbox</span>
        <Link to="/overview" className="text-sm font-medium hover:underline">Sign in to the desk</Link>
      </header>
      <main className={cx('grid min-h-0 flex-1', id ? 'lg:grid-cols-[19rem_minmax(20rem,28rem)_minmax(0,1fr)]' : 'lg:grid-cols-[19rem_minmax(0,1fr)]')}>
        <div className="bg-card p-5 lg:overflow-y-auto">
          <h1 className="sign text-xl">Play the customer</h1>
          <form className="mt-4" onSubmit={(e) => { e.preventDefault(); start.mutate() }}>
            <fieldset disabled={start.isPending}><legend className="text-ink mb-2 font-medium">What went wrong</legend>
              <div className="grid gap-1.5 max-lg:grid-cols-2">{SCENES.map((s) => (
                <label key={s.reason} className={cx('cursor-pointer rounded-md border px-3 py-2 transition-colors has-focus-visible:outline-2', s.reason === reason ? 'border-ink bg-sign-soft' : 'border-line hover:border-line-2')}>
                  <input type="radio" name="reason" value={s.reason} checked={s.reason === reason} onChange={() => setReason(s.reason)} className="sr-only" /><span className="text-ink block font-medium">{s.title}</span><span className="text-muted block text-sm max-sm:hidden">{s.courier}</span>
                </label>
              ))}</div>
            </fieldset>
            <label className="mt-4 block"><span className="text-ink mb-1 block font-medium">Your language</span><select className="field" value={language} onChange={(e) => setLanguage(e.target.value as Lang)}>{Object.entries(LANG).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
            <Button type="submit" variant={id ? 'secondary' : 'sign'} busy={start.isPending} className="mt-3 h-10 w-full">{start.isPending ? 'Creating the parcel…' : id ? <><RotateCcw size={14} /> New chat</> : <>Start the chat <ArrowRight size={15} /></>}</Button>
            {start.error && <p role="alert" className="text-bad mt-2">{start.error.message}</p>}
          </form>
          {id && (
            <div className="border-line mt-5 border-t pt-4">
              {silent}
              <p className="text-ink mt-4 mb-2 font-medium">Try saying</p>
              <ul className="space-y-1.5">{scene.say.map((t) => <li key={t}><button type="button" disabled={say.isPending || !!call} onClick={() => say.mutate(t)} className="border-line-2 hover:border-ink-3 text-ink w-full rounded-md border px-3 py-1.5 text-left text-sm disabled:opacity-50">{t}</button></li>)}</ul>
              {say.error && <p role="alert" className="text-bad mt-2">{say.error.message}</p>}
            </div>
          )}
        </div>
        <div ref={chat} className={cx('border-line relative min-h-0 border-x max-lg:border-y', id ? 'h-[min(44rem,85dvh)] lg:h-full' : 'grid place-items-center p-6 max-lg:hidden')}>
          {id ? <><div inert={!!call} className="h-full"><ChatPanel key={id} id={id} className="h-full" /></div>{call && <CallPanel key={call} id={call} item={talk?.item} trace={trace} suggest={scene.say.slice(0, 2)} onChange={refresh} close={() => { setCall(null); refresh(); requestAnimationFrame(() => chat.current?.querySelector<HTMLElement>('[role=log]')?.focus({ preventScroll: true })) }} />}</> : (
            <div className="w-full max-w-2xl"><p className="text-muted text-sm">The courier wrote</p><p className="sign text-ink mt-1 text-[2rem] leading-9">{scene.courier}</p><div className="centre-line my-8 h-1.5" aria-hidden="true" /><ol className="grid gap-6 md:grid-cols-3">{([['Pick what went wrong', 'Each chat creates its own test parcel.'], ['Answer as the customer', 'Any language, switch whenever you like.'], ['See the TMS answer', 'You are told “booked” only after it accepts.']] as const).map(([k, v], i) => <li key={k}><span className="sign text-muted text-xl leading-6">{i + 1}</span><span className="text-ink mt-1 block font-medium">{k}</span><span className="text-muted block text-sm">{v}</span></li>)}</ol></div>
          )}
        </div>
        {id && <section aria-label="What the agent did" className="bg-card min-h-0 p-5 lg:overflow-y-auto" tabIndex={0}>
          <h2 className="sign text-xl">What the agent did</h2>
          {!trace ? <p className="text-muted mt-1">Its decisions and the TMS receipts appear here.</p> : (
            <>
              <p className="text-muted mt-1 mb-2">Next: {trace.next_action.toLowerCase()}</p>
              <div className="border-line mb-4 border-b"><Tabs label="Agent record" value={tab} onChange={setTab} items={[{ key: 'decisions', label: 'Decisions', count: trace.decisions.length }, { key: 'receipts', label: 'TMS receipts', count: written }]} /></div>
              {tab === 'decisions' ? <>{trace.calls.map((c) => <CallEntry key={c.id} call={c} />)}<Decisions items={trace.decisions} /></> : <Receipts items={trace.receipts} />}
              <div className="border-line mt-6 flex flex-wrap items-center justify-between gap-3 border-t pt-4"><span className="text-muted text-sm">Operators see the same record for every parcel.</span><Link to="/overview" className={buttonClass('secondary', true)}>Open the desk</Link></div>
            </>
          )}
        </section>}
      </main>
    </div>
  )
}
