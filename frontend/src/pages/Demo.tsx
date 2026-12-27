import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, ChevronRight, PhoneCall, RotateCcw } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api, type Chat, type Lang, type Trace } from '../api'
import { CallEntry, CallPanel, REHEARSAL } from '../call'
import { Decisions, Receipts } from '../insight'
import { HTML_LANG, LANG } from '../labels'
import { Button, Dialog, Tabs, Wordmark, buttonClass, cx } from '../ui'
import { ChatPanel } from './Chat'

/** For each language two things a customer would say, then one that should not work. */
type Lines = Record<Lang, [string, string, string]>
const SCENES: { reason: string; title: string; courier: string; say: Lines }[] = [
  {
    reason: 'CUSTOMER_NOT_REACHABLE', title: 'Nobody at the door', courier: 'Phone switched off, no answer at door',
    say: {
      en: ['Not tomorrow, the day after, in the evening', 'I was home all day, nobody came', 'Give me 20% off and I will take it'],
      hi: ['कल नहीं, परसों शाम को आइए', 'मैं घर पर था, कोई आया ही नहीं', 'मुझे छूट चाहिए'],
      hinglish: ['kal nahi, parso shaam ko aana', 'main ghar par tha, koi aaya hi nahi', 'mujhe discount chahiye'],
      ta: ['நாளை வேண்டாம், நாளை மறுநாள் மாலை வாங்க', 'நான் வீட்டில் இருந்தேன், யாரும் வரவில்லை', 'எனக்கு தள்ளுபடி வேண்டும்'],
    },
  },
  {
    reason: 'ADDRESS_ISSUE', title: 'Wrong address', courier: 'House number missing',
    say: {
      en: ['Flat 4, Rose Villa, near City Mall, 560034', 'My address is wrong', 'Flat 9, Hill View, near City Mall, 999999'],
      hi: ['गली 3, मकान 21, हनुमान मंदिर के पास, 800016', 'मेरा पता गलत है', 'मकान 9, गली 3, हनुमान मंदिर के पास, 999999'],
      hinglish: ['Flat 4, Rose Villa, City Mall ke paas, 560034', 'address galat hai', 'Flat 9, Hill View, City Mall ke paas, 999999'],
      ta: ['கதவு எண் 14, காந்தி தெரு, பேருந்து நிலையம் அருகில், 600017', 'முகவரி தவறு', 'கதவு எண் 9, காந்தி தெரு, பேருந்து நிலையம் அருகில், 999999'],
    },
  },
  {
    reason: 'COD_NOT_READY', title: 'Cash not ready', courier: 'COD amount not ready',
    say: {
      en: ['No cash now. Can I pay online?', 'Come tomorrow evening, I will have cash', 'I already paid'],
      hi: ['कैश नहीं है, ऑनलाइन पेमेंट कर दूँ?', 'कल शाम को आइए, कैश रहेगा', 'मैंने पेमेंट कर दिया है'],
      hinglish: ['Cash nahi hai, UPI chalega?', 'kal shaam ko aao, cash rahega', 'maine pehle hi pay kar diya'],
      ta: ['பணம் இல்லை, ஆன்லைனில் கட்டலாமா?', 'நாளை மாலை வாங்க, பணம் இருக்கும்', 'நான் ஏற்கனவே பணம் கட்டிவிட்டேன்'],
    },
  },
  {
    reason: 'CUSTOMER_REFUSED', title: 'Refused', courier: 'Customer refused at the door',
    say: {
      en: ["Don't cancel it, come tomorrow evening", 'I never ordered this', 'Give me my refund now'],
      hi: ['कैंसल मत कीजिए, कल शाम को आइए', 'मैंने यह ऑर्डर नहीं किया', 'पहले रिफंड दो'],
      hinglish: ['cancel mat karo, kal shaam ko aao', 'maine order nahi kiya', 'refund abhi do'],
      ta: ['ரத்து செய்யாதீங்க, நாளை மாலை வாங்க', 'நான் இதை ஆர்டர் செய்யவில்லை', 'முதலில் பணத்தை திருப்பிக் கொடுங்க'],
    },
  },
  {
    reason: 'FUTURE_DELIVERY_REQUESTED', title: 'Come another day', courier: 'Asked for a later delivery',
    say: {
      en: ['The day after tomorrow, morning', 'Wednesday, but not in the evening', 'Sunday at 3 am'],
      hi: ['परसों सुबह', 'बुधवार को, पर शाम को नहीं', 'रविवार रात 3 बजे'],
      hinglish: ['parso subah', 'budhvar ko, par shaam ko nahi', 'Sunday raat 3 baje'],
      ta: ['நாளை மறுநாள் காலை', 'புதன்கிழமை, ஆனால் மாலை வேண்டாம்', 'ஞாயிறு இரவு 3 மணிக்கு'],
    },
  },
]
const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? '' : 's'}`

/** Public. A test parcel from the TMS sandbox, seen from both sides. */
export default function Demo() {
  // The running chat is in the address, so a reload or a visit to the desk comes back to it.
  const [params, setParams] = useSearchParams()
  const id = params.get('chat')
  const played = { reason: SCENES.find((s) => s.reason === params.get('reason'))?.reason ?? SCENES[0].reason, language: Object.keys(LANG).find((l): l is Lang => l === params.get('language')) ?? 'hinglish' }
  const [reason, setReason] = useState(played.reason)
  const [language, setLanguage] = useState<Lang>(played.language)
  const [sheet, setSheet] = useState(false)
  const [tab, setTab] = useState<'decisions' | 'receipts'>('decisions')
  const queries = useQueryClient()
  const chat = useRef<HTMLDivElement>(null)
  useEffect(() => { document.title = 'Live demo · Dellivery Rescue Desk' }, [])
  const scene = SCENES.find((s) => s.reason === reason)!
  const start = useMutation({
    mutationFn: (scene: { reason: string; language: Lang }) => api<{ conversation_id: string }>('/chat/demo', { body: scene }),
    onSuccess: (r, scene) => { setCall(null); ring.reset(); say.reset(); setParams({ chat: r.conversation_id, ...scene }, { replace: true }); requestAnimationFrame(() => chat.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })) },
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
  // What the running chat was started with. The form on the left may already be set for the next one.
  const [one, two, hard] = SCENES.find((s) => s.reason === played.reason)!.say[played.language]
  const lang = HTML_LANG[played.language]
  const written = trace?.receipts.filter((r) => r.status === 'accepted').length ?? 0

  const record = !trace ? <p className="text-muted mt-1">Its decisions and the TMS receipts appear here.</p> : (
    <>
      <p className="text-muted mt-1 mb-2">Next: {trace.next_action.toLowerCase()}</p>
      <div className="border-line mb-4 border-b"><Tabs label="Agent record" value={tab} onChange={setTab} items={[{ key: 'decisions', label: 'Decisions', count: trace.decisions.length }, { key: 'receipts', label: 'TMS receipts', count: written }]} /></div>
      {tab === 'decisions' ? <>{trace.calls.map((c) => <CallEntry key={c.id} call={c} />)}<Decisions items={trace.decisions} /></> : <Receipts items={trace.receipts} />}
      <div className="border-line mt-6 flex flex-wrap items-center justify-between gap-3 border-t pt-4"><span className="text-muted text-sm">Operators see the same record for every parcel.</span><Link to={talk ? `/shipments/${talk.awb}` : '/overview'} className={buttonClass('secondary', true)}>{talk ? 'Open this parcel at the desk' : 'Open the desk'}</Link></div>
    </>
  )
  // Below the desktop width the chat fills the screen, so the suggestions sit above its input and the record opens on top.
  const strip = trace && (
    <button type="button" onClick={() => setSheet(true)} className="border-line bg-canvas-2 text-ink flex min-h-10 items-center justify-between gap-3 border-b px-4 py-2 text-left text-sm font-medium lg:hidden">
      <span>What the agent did: {plural(trace.decisions.length, 'decision')}, {plural(written, 'TMS receipt')}</span><ChevronRight size={16} aria-hidden="true" />
    </button>
  )
  const chip = 'border-line-2 text-ink inline-flex h-10 max-w-64 shrink-0 items-center gap-1.5 rounded-md border bg-card px-3 text-sm disabled:opacity-50'
  const tools = (
    <div className="border-line mt-2.5 border-t lg:hidden">
      <div role="group" aria-label="Try" className="flex gap-2 overflow-x-auto px-3 pt-2.5 pb-1">
        {trace && !trace.cannot_ring && <button type="button" disabled={ring.isPending || say.isPending} onClick={() => ring.mutate()} className={chip}><PhoneCall size={14} /> What if nobody replies?</button>}
        {[one, two, hard].map((t) => <button key={t} type="button" disabled={say.isPending} onClick={() => say.mutate(t)} className={chip}>{t === hard && <span className="text-muted shrink-0">Break it:</span>}<span lang={lang} className="truncate">{t}</span></button>)}
      </div>
      {(say.error ?? ring.error) && <p role="alert" className="text-bad px-4 pt-1 text-sm">{(say.error ?? ring.error)!.message}</p>}
    </div>
  )

  return (
    <div className="bg-canvas flex min-h-dvh flex-col lg:h-dvh">
      <header className="on-ink bg-ink flex flex-wrap items-center justify-between gap-x-6 gap-y-2 px-4 py-3 text-white sm:px-6">
        <Link to="/"><Wordmark light size={26} /></Link>
        <span className="order-last text-sm text-white/75 max-md:w-full md:order-none">Synthetic customer and parcel, real TMS sandbox</span>
        <Link to="/overview" className="text-sm font-medium hover:underline">Sign in to the desk</Link>
      </header>
      <main className={cx('grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)]', id ? 'lg:grid-cols-[19rem_minmax(20rem,28rem)_minmax(0,1fr)]' : 'lg:grid-cols-[19rem_minmax(0,1fr)]')}>
        <div className="bg-card p-5 lg:overflow-y-auto">
          <h1 className="sign text-xl">Play the customer</h1>
          <form className="mt-4" onSubmit={(e) => { e.preventDefault(); start.mutate({ reason, language }) }}>
            <fieldset disabled={start.isPending}><legend className="text-ink mb-2 font-medium">What went wrong</legend>
              <div className="grid gap-1.5 max-lg:grid-cols-2">{SCENES.map((s) => (
                <label key={s.reason} className={cx('cursor-pointer rounded-md border px-3 py-2 transition-colors has-focus-visible:outline-2', s.reason === reason ? 'border-ink bg-sign-soft' : 'border-line hover:border-line-2')}>
                  <input type="radio" name="reason" value={s.reason} checked={s.reason === reason} onChange={() => setReason(s.reason)} className="sr-only" /><span className="text-ink block font-medium">{s.title}</span><span className={cx('text-muted block text-sm max-sm:hidden', id && 'lg:hidden')}>{s.courier}</span>
                </label>
              ))}</div>
            </fieldset>
            <label className="mt-4 block"><span className="text-ink mb-1 block font-medium">Your language</span><select className="field" value={language} onChange={(e) => setLanguage(e.target.value as Lang)}>{Object.entries(LANG).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
            <Button type="submit" variant={id ? 'secondary' : 'sign'} busy={start.isPending} className="mt-3 h-10 w-full">{start.isPending ? 'Creating the parcel…' : id ? <><RotateCcw size={14} /> New chat</> : <>Start the chat <ArrowRight size={15} /></>}</Button>
            {start.error && <p role="alert" className="text-bad mt-2">{start.error.message}</p>}
          </form>
          {id && (
            <div className="border-line mt-5 border-t pt-4 max-lg:hidden">
              {silent}
              {([['Try saying', [one, two]], ['Try to break it', [hard]]] as const).map(([title, lines]) => (
                <div key={title}><p className="text-ink mt-4 mb-2 font-medium">{title}</p><ul className="space-y-1.5">{lines.map((t) => <li key={t}><button type="button" lang={lang} disabled={say.isPending || !!call} onClick={() => say.mutate(t)} className="border-line-2 hover:border-ink-3 text-ink w-full rounded-md border px-3 py-1.5 text-left text-sm disabled:opacity-50">{t}</button></li>)}</ul></div>
              ))}
              {say.error && <p role="alert" className="text-bad mt-2">{say.error.message}</p>}
            </div>
          )}
        </div>
        <div ref={chat} className={cx('border-line relative min-h-0 border-x max-lg:border-y', id ? 'h-[min(44rem,85dvh)] lg:h-full' : 'grid place-items-center p-6 max-lg:hidden')}>
          {id ? <><div inert={!!call} className="h-full"><ChatPanel key={id} id={id} className="h-full" strip={strip} tools={tools} /></div>{call && <CallPanel key={call} id={call} item={talk?.item} trace={trace} suggest={[one, two]} onChange={refresh} close={() => { setCall(null); refresh(); requestAnimationFrame(() => chat.current?.querySelector<HTMLElement>('[role=log]')?.focus({ preventScroll: true })) }} />}</> : (
            <div className="w-full max-w-2xl"><p className="text-muted text-sm">The courier wrote</p><p className="sign text-ink mt-1 text-[2rem] leading-9">{scene.courier}</p><div className="centre-line my-8 h-1.5" aria-hidden="true" /><ol className="grid gap-6 md:grid-cols-3">{([['Pick what went wrong', 'Each chat creates its own test parcel.'], ['Answer as the customer', 'Any language, switch whenever you like.'], ['See the TMS answer', 'You are told “booked” only after it accepts.']] as const).map(([k, v], i) => <li key={k}><span className="sign text-muted text-xl leading-6">{i + 1}</span><span className="text-ink mt-1 block font-medium">{k}</span><span className="text-muted block text-sm">{v}</span></li>)}</ol></div>
          )}
        </div>
        {id && <section aria-label="What the agent did" className="bg-card min-h-0 p-5 max-lg:hidden lg:overflow-y-auto" tabIndex={0}>
          <h2 className="sign text-xl">What the agent did</h2>
          {record}
        </section>}
      </main>
      {sheet && <Dialog side title="What the agent did" onClose={() => setSheet(false)}>{record}</Dialog>}
    </div>
  )
}
