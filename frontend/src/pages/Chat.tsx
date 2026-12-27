import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, MapPin, Package, Phone, Send } from 'lucide-react'
import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react'
import { useParams } from 'react-router'
import { ApiError, api, type Chat as ChatData, type Lang } from '../api'
import { HTML_LANG, clock, inr } from '../labels'
import { Empty, Logo, Skeleton, cx } from '../ui'

const COPY: Record<Lang, Record<string, string>> = {
  en: { wait: 'Reply needed', confirm: 'Please confirm', check: 'Checking', done: 'Request recorded', team: 'With our team', off: 'Messages stopped', today: 'Today', yes: 'Yes, correct', no: 'No, change it', place: 'Type a message', send: 'Send', online: 'Pay online', ret: 'Return it', enter: 'Enter address', house: 'House or flat number, street', land: 'Nearby landmark', pin: 'Pincode', busy: 'Checking with the courier system…', stopped: 'You will not get more messages from us.', human: 'You are chatting with our delivery team.', keep: 'No, I want the parcel', back: 'Yes, return it', crew: 'Delivery team', again: 'Try again', paid: 'Online', l: 'landmark', p: 'pincode', call: 'On the call' },
  hi: { wait: 'जवाब चाहिए', confirm: 'कृपया पुष्टि करें', check: 'जाँच जारी है', done: 'अनुरोध दर्ज', team: 'हमारी टीम के पास', off: 'संदेश बंद', today: 'आज', yes: 'हाँ, सही है', no: 'नहीं, बदलना है', place: 'संदेश लिखें', send: 'भेजें', online: 'ऑनलाइन भुगतान', ret: 'वापस भेज दें', enter: 'पता लिखें', house: 'मकान या फ़्लैट नंबर, गली', land: 'पास का लैंडमार्क', pin: 'पिनकोड', busy: 'कूरियर सिस्टम से जाँच हो रही है…', stopped: 'अब हमारी ओर से कोई संदेश नहीं आएगा।', human: 'आप हमारी डिलीवरी टीम से बात कर रहे हैं।', keep: 'नहीं, मुझे पार्सल चाहिए', back: 'हाँ, वापस भेज दें', crew: 'डिलीवरी टीम', again: 'दोबारा कोशिश करें', paid: 'ऑनलाइन', l: 'लैंडमार्क', p: 'पिनकोड', call: 'कॉल पर' },
  hinglish: { wait: 'Reply chahiye', confirm: 'Please confirm karein', check: 'Check ho raha hai', done: 'Request note ho gayi', team: 'Hamari team ke paas', off: 'Messages band', today: 'Aaj', yes: 'Haan, sahi hai', no: 'Nahi, change karna hai', place: 'Message likhein', send: 'Bhejein', online: 'Online payment', ret: 'Wapas bhej do', enter: 'Address likhein', house: 'House ya flat number, street', land: 'Paas ka landmark', pin: 'Pincode', busy: 'Courier system se check ho raha hai…', stopped: 'Ab hamari taraf se koi message nahi aayega.', human: 'Aap hamari delivery team se baat kar rahe hain.', keep: 'Nahi, mujhe parcel chahiye', back: 'Haan, wapas bhej do', crew: 'Delivery team', again: 'Dobara try karein', paid: 'Online', l: 'landmark', p: 'pincode', call: 'Call par' },
  ta: { wait: 'பதில் தேவை', confirm: 'உறுதிப்படுத்தவும்', check: 'சரிபார்க்கிறோம்', done: 'கோரிக்கை பதிவானது', team: 'எங்கள் குழுவிடம்', off: 'செய்திகள் நிறுத்தப்பட்டன', today: 'இன்று', yes: 'ஆம், சரி', no: 'இல்லை, மாற்ற வேண்டும்', place: 'செய்தியை எழுதுங்கள்', send: 'அனுப்பு', online: 'ஆன்லைன் பேமெண்ட்', ret: 'திருப்பி அனுப்புங்கள்', enter: 'முகவரியை உள்ளிடவும்', house: 'வீடு அல்லது ஃபிளாட் எண், தெரு', land: 'அருகிலுள்ள அடையாளம் (landmark)', pin: 'பின்கோடு', busy: 'கூரியர் சிஸ்டத்தில் சரிபார்க்கிறோம்…', stopped: 'இனி எங்களிடமிருந்து செய்தி வராது.', human: 'எங்கள் டெலிவரி குழுவுடன் பேசுகிறீர்கள்.', keep: 'இல்லை, எனக்கு வேண்டும்', back: 'ஆம், திருப்பி அனுப்புங்கள்', crew: 'டெலிவரி குழு', again: 'மீண்டும் முயற்சிக்கவும்', paid: 'ஆன்லைன்', l: 'அடையாளம்', p: 'பின்கோடு', call: 'அழைப்பில்' },
}

const Chip = ({ children, onClick, active }: { children: React.ReactNode; onClick: () => void; active?: boolean }) => (
  <button type="button" onClick={onClick} aria-pressed={active} className={cx('min-h-10 rounded-full border px-4 py-1.5 text-base font-medium transition-colors', active ? 'border-ink bg-ink text-white' : 'border-ink-3 bg-card text-ink hover:bg-sign-soft')}>
    {children}
  </button>
)

function Controls({ chat, send }: { chat: ChatData; send: (text: string) => void }) {
  const c = COPY[chat.language]
  const [date, setDate] = useState<string | null>(null)
  const [form, setForm] = useState(false)
  const h = chat.hint
  if (!h) return null
  if (h.kind === 'confirm')
    return (
      <div className="flex flex-wrap gap-2">
        <Chip onClick={() => send(h.rto ? c.back : c.yes)}>{h.rto ? c.back : c.yes}</Chip>
        <Chip onClick={() => send(h.rto ? c.keep : c.no)}>{h.rto ? c.keep : c.no}</Chip>
      </div>
    )
  if (h.kind === 'address') {
    if (!form) return <Chip onClick={() => setForm(true)}><MapPin size={14} className="mr-1.5 inline" />{c.enter}</Chip>
    return (
      <form
        className="grid grid-cols-2 gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          const f = new FormData(e.currentTarget)
          const v = (k: string) => String(f.get(k)).trim().replace(/[\n;]/g, ' ')
          setForm(false)
          send(`${v('house')}, ${c.l} ${v('land').replace(/,/g, ' ')}, ${c.p} ${v('pin')}`)
        }}
      >
        <input name="house" required autoFocus aria-label={c.house} placeholder={c.house} className="field col-span-2 h-11" />
        <input name="land" required aria-label={c.land} placeholder={c.land} className="field h-11" />
        <input name="pin" required inputMode="numeric" aria-label={c.pin} placeholder={c.pin} className="field h-11" />
        <button className="bg-sign text-ink col-span-2 h-11 rounded-md font-semibold">{c.send}</button>
      </form>
    )
  }
  const picked = h.days.find((d) => d.date === date) ?? (h.days.length === 1 ? h.days[0] : null)
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        {h.days.map((d) => <Chip key={d.date} active={picked?.date === d.date} onClick={() => setDate(d.date)}>{d.label}</Chip>)}
        {h.can_prepay && <Chip onClick={() => send(c.online)}>{c.online}</Chip>}
        {h.can_return && <Chip onClick={() => send(c.ret)}>{c.ret}</Chip>}
      </div>
      {picked && <div className="rise flex flex-wrap gap-2">{picked.slots.map((s) => <Chip key={s.key} onClick={() => send(`${picked.label}, ${s.label}`)}>{s.label}</Chip>)}</div>}
    </div>
  )
}

function status(chat: ChatData): [string, string] {
  if (chat.opted_out) return ['off', 'bg-white/50']
  if (chat.with_human) return ['team', 'bg-warn-mark']
  if (chat.waiting_for_team) return ['team', 'bg-warn-mark']
  if (chat.state === 'ACTION_PENDING') return ['check', 'bg-warn-mark']
  if (chat.state === 'CONFIRMING_ACTION') return ['confirm', 'bg-white']
  return ['RESOLVED', 'REFUSED', 'CLOSED'].includes(chat.state) ? ['done', 'bg-[#35c98d]'] : ['wait', 'bg-white']
}
const dayKey = (iso: string) => new Date(iso).toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' })

/** `strip` sits under the header and `tools` above the input. The public demo uses them. */
export function ChatPanel({ id, className, strip, tools }: { id: string; className?: string; strip?: ReactNode; tools?: ReactNode }) {
  const queries = useQueryClient()
  const { data: chat, error, isPending } = useQuery({
    queryKey: ['chat', id],
    queryFn: () => api<ChatData>(`/chat/${id}`),
    refetchInterval: 3_000,
  })
  const [text, setText] = useState('')
  const box = useRef<HTMLDivElement>(null)
  const seen = useRef(false)
  const m = useMutation({
    mutationFn: (t: string) => api<ChatData>(`/chat/${id}/messages`, { body: { text: t } }),
    onMutate: () => queries.cancelQueries({ queryKey: ['chat', id] }),
    onSuccess: (d) => {
      queries.setQueryData(['chat', id], d)
      queries.invalidateQueries({ queryKey: ['trace', id] })
      queries.invalidateQueries({ queryKey: ['shipment', d.awb] })
    },
  })
  const count = chat?.messages.length ?? 0
  useEffect(() => {
    box.current?.scrollTo({ top: box.current.scrollHeight, behavior: seen.current ? 'smooth' : 'auto' })
    seen.current = count > 0
  }, [count, m.isPending, chat?.hint?.kind])

  if (error && !chat) return <Empty title={error instanceof ApiError && error.status === 404 ? 'This chat link is not valid' : 'The chat could not be loaded'}>Open the latest link from your delivery message.</Empty>
  if (isPending) return <div className={cx('space-y-3 p-4', className)}><Skeleton className="h-28 w-4/5" /></div>

  const c = COPY[chat.language]
  const send = (t: string) => {
    if (!t.trim() || m.isPending) return
    setText('')
    m.mutate(t.trim())
  }
  // A poll can already include the message that is still being answered.
  const lastCustomer = [...chat.messages].reverse().find((x) => x.sender === 'customer')
  const showDraft = m.isPending && lastCustomer?.text !== m.variables

  const [state, dot] = status(chat)
  const today = dayKey(new Date().toISOString())
  return (
    <div lang={HTML_LANG[chat.language]} className={cx('flex flex-col bg-canvas', className)}>
      <header className="bg-ink on-ink flex items-center gap-3 px-4 py-2.5 text-white">
        <Logo size={34} />
        <div className="min-w-0 flex-1 leading-tight">
          <h2 className="sign text-lg leading-5 text-white">Dellivery</h2>
          <p role="status" className="mt-0.5 flex items-center gap-1.5 text-xs text-white/85"><span aria-hidden="true" className={cx('size-1.5 rounded-full', dot)} />{c[state]}</p>
        </div>
      </header>
      <div className="border-line bg-card flex items-center gap-3 border-b px-4 py-2">
        <Package size={18} strokeWidth={1.7} className="text-ok shrink-0" aria-hidden="true" />
        <p className="min-w-0 flex-1 leading-tight"><span className="text-ink block truncate font-medium">{chat.item}</span><span className="text-muted block truncate text-xs">{chat.brand} · <span className="font-mono text-xs">{chat.awb}</span></span></p>
        <p className="text-right leading-tight">{chat.amount > 0 && <span className="text-ink block font-medium">{inr(chat.amount)}</span>}<span className="text-muted block text-xs">{chat.payment_mode === 'COD' ? 'COD' : c.paid}</span></p>
      </div>
      {strip}
      <div ref={box} role="log" aria-label="Messages" tabIndex={0} className="flex-1 space-y-1.5 overflow-y-auto px-3 py-4 sm:px-4">
        {chat.messages.map((x, i) => {
          const me = x.sender === 'customer'
          const prev = chat.messages[i - 1]
          const turn = !prev || prev.sender !== x.sender
          const newDay = !prev || dayKey(prev.at) !== dayKey(x.at)
          return (
            <Fragment key={x.id}>
            {newDay && <p className="py-1 text-center"><span className="bg-card text-muted rounded-md px-2.5 py-1 text-xs shadow-[0_1px_1px_rgb(23_25_27/.08)]">{dayKey(x.at) === today ? c.today : new Date(x.at).toLocaleDateString(chat.language === 'hinglish' ? 'en-IN' : `${chat.language}-IN`, { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'long' })}</span></p>}
            <div className={cx('rise flex', me ? 'justify-end' : 'justify-start', turn && !newDay && 'pt-1.5')}>
              <div className={cx('text-ink max-w-[84%] rounded-xl px-3 pt-2 pb-1.5 text-[0.9375rem] leading-relaxed break-words whitespace-pre-line shadow-[0_1px_1px_rgb(23_25_27/.12)]', me ? 'bg-sign-soft' : 'bg-card', turn && (me ? 'rounded-tr-[3px]' : 'rounded-tl-[3px]'))}>
                {x.sender === 'human' && <span className="text-ok block text-xs font-semibold">{c.crew}</span>}
                {x.text}
                <span className="text-muted mt-0.5 flex items-center justify-end gap-1 text-xs">{x.on_call && <span className="mr-1 flex items-center gap-1"><Phone size={12} aria-hidden="true" />{c.call}</span>}{clock(x.at)}{me && <Check size={13} className="text-ok" aria-label="Received" />}</span>
              </div>
            </div>
            </Fragment>
          )
        })}
        {showDraft && <div className="flex justify-end"><div className="text-ink max-w-[84%] rounded-xl rounded-tr-[3px] bg-sign-soft px-3 py-2 text-[0.9375rem] break-words opacity-70">{m.variables}</div></div>}
        {m.isPending && <p role="status" className="bg-card text-muted flex w-fit items-center gap-2.5 rounded-xl rounded-tl-[3px] px-3 py-2 text-sm"><span className="dots text-ok flex gap-1" aria-hidden="true"><i /><i /><i /></span>{c.busy}</p>}
        {m.error && (
          <div role="alert" className="bg-bad-soft text-bad flex items-center justify-between gap-2 rounded-md px-3 py-2 text-sm">{m.error.message}<button className="font-medium underline" onClick={() => m.mutate(m.variables)}>{c.again}</button></div>
        )}
      </div>
      {chat.opted_out ? (
        <p className="border-line bg-card text-muted border-t px-4 py-4 text-center">{c.stopped}</p>
      ) : (
        <div className="border-line bg-card border-t">
          {!m.isPending && chat.hint && <div className="px-3 pt-3"><Controls key={count} chat={chat} send={send} /></div>}
          {chat.with_human && <p className="text-muted px-4 pt-2 text-xs">{c.human}</p>}
          {tools}
          <form className="flex items-center gap-2 p-3" onSubmit={(e) => { e.preventDefault(); send(text) }}>
            <input aria-label={c.place} placeholder={c.place} value={text} maxLength={2000} onChange={(e) => setText(e.target.value)} className="field h-11 rounded-full px-4 text-base" />
            <button aria-label={c.send} disabled={!text.trim() || m.isPending} className="bg-ink hover:bg-ink-2 grid size-11 shrink-0 place-items-center rounded-full text-white disabled:opacity-40"><Send size={18} /></button>
          </form>
        </div>
      )}
    </div>
  )
}

export function ChatPage() {
  const { id = '' } = useParams()
  return (
    <main className="bg-canvas-2 flex h-dvh justify-center">
      <h1 className="sr-only">Your delivery chat</h1>
      <ChatPanel id={id} className="h-full w-full max-w-xl sm:shadow-lg" />
    </main>
  )
}
