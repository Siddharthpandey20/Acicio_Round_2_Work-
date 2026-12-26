import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCheck, MapPin, Send } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router'
import { ApiError, api, type Chat as ChatData, type Lang } from '../api'
import { HTML_LANG, clock, inr } from '../labels'
import { Empty, Logo, Skeleton, cx } from '../ui'

const COPY: Record<Lang, Record<string, string>> = {
  en: { yes: 'Yes, correct', no: 'No, change it', place: 'Type a message', send: 'Send', online: 'Pay online', ret: 'Return it', enter: 'Enter address', house: 'House or flat number, street', land: 'Nearby landmark', pin: 'Pincode', busy: 'Checking with the courier system…', stopped: 'You will not get more messages about this order.', human: 'You are chatting with our delivery team.', keep: 'No, keep it' },
  hi: { yes: 'हाँ, सही है', no: 'नहीं, बदलना है', place: 'संदेश लिखें', send: 'भेजें', online: 'ऑनलाइन भुगतान', ret: 'वापस भेज दें', enter: 'पता लिखें', house: 'मकान या फ़्लैट नंबर, गली', land: 'पास का लैंडमार्क', pin: 'पिनकोड', busy: 'कूरियर सिस्टम से जाँच हो रही है…', stopped: 'इस ऑर्डर के बारे में अब कोई संदेश नहीं आएगा।', human: 'आप हमारी डिलीवरी टीम से बात कर रहे हैं।', keep: 'नहीं, रहने दें' },
  hinglish: { yes: 'Haan, sahi hai', no: 'Nahi, change karna hai', place: 'Message likhein', send: 'Bhejein', online: 'Online payment', ret: 'Wapas bhej do', enter: 'Address likhein', house: 'House ya flat number, street', land: 'Paas ka landmark', pin: 'Pincode', busy: 'Courier system se check ho raha hai…', stopped: 'Is order ke baare mein ab koi message nahi aayega.', human: 'Aap hamari delivery team se baat kar rahe hain.', keep: 'Nahi, rehne do' },
  ta: { yes: 'ஆம், சரி', no: 'இல்லை, மாற்ற வேண்டும்', place: 'செய்தியை எழுதுங்கள்', send: 'அனுப்பு', online: 'ஆன்லைன் கட்டணம்', ret: 'திருப்பி அனுப்பு', enter: 'முகவரியை உள்ளிடவும்', house: 'வீடு அல்லது ஃபிளாட் எண், தெரு', land: 'அருகிலுள்ள அடையாளம்', pin: 'பின்கோடு', busy: 'கூரியர் சிஸ்டத்தில் சரிபார்க்கிறோம்…', stopped: 'இந்த ஆர்டர் பற்றி இனி செய்தி வராது.', human: 'எங்கள் டெலிவரி குழுவுடன் பேசுகிறீர்கள்.', keep: 'இல்லை, வேண்டாம்' },
}

const Chip = ({ children, onClick, active }: { children: React.ReactNode; onClick: () => void; active?: boolean }) => (
  <button type="button" onClick={onClick} aria-pressed={active} className={cx('min-h-10 rounded-full border px-4 py-1.5 text-[0.875rem] font-medium transition-colors', active ? 'border-teal bg-teal text-white' : 'border-teal/40 bg-card text-teal-2 hover:bg-teal-soft')}>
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
        <Chip onClick={() => send(c.yes)}>{c.yes}</Chip>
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
          send(`${v('house')}, landmark ${v('land').replace(/,/g, ' ')}, pincode ${v('pin')}`)
        }}
      >
        <input name="house" required autoFocus aria-label={c.house} placeholder={c.house} className="field col-span-2 h-11" />
        <input name="land" required aria-label={c.land} placeholder={c.land} className="field h-11" />
        <input name="pin" required inputMode="numeric" aria-label={c.pin} placeholder={c.pin} className="field h-11" />
        <button className="bg-teal col-span-2 h-11 rounded-md font-medium text-white">{c.send}</button>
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

export function ChatPanel({ id, className }: { id: string; className?: string }) {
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

  return (
    <div lang={HTML_LANG[chat.language]} className={cx('flex flex-col bg-[#e7ebef]', className)}>
      <header className="bg-teal-2 flex items-center gap-3 px-4 py-2.5 text-white">
        <Logo size={36} />
        <div className="min-w-0 flex-1 leading-tight">
          <h2 className="font-semibold">Dellivery</h2>
          <p className="truncate text-xs text-white/80">{chat.brand} · {chat.item} · {inr(chat.amount)}</p>
        </div>
      </header>
      <div ref={box} role="log" aria-label="Messages" tabIndex={0} className="flex-1 space-y-2 overflow-y-auto px-3 py-4 sm:px-4">
        {chat.messages.map((x) => {
          const me = x.sender === 'customer'
          return (
            <div key={x.id} className={cx('rise flex', me ? 'justify-end' : 'justify-start')}>
              <div className={cx('text-ink max-w-[84%] rounded-xl px-3 pt-2 pb-1.5 text-[0.9375rem] leading-relaxed break-words whitespace-pre-line shadow-[0_1px_1px_rgb(20_33_58/.12)]', me ? 'rounded-tr-sm bg-[#d5eee6]' : 'bg-card rounded-tl-sm')}>
                {x.sender === 'human' && <span className="text-teal block text-xs font-semibold">Delivery team</span>}
                {x.text}
                <span className="text-muted mt-0.5 flex items-center justify-end gap-1 text-2xs">{clock(x.at)}{me && <CheckCheck size={13} className="text-teal" aria-label="Delivered" />}</span>
              </div>
            </div>
          )
        })}
        {showDraft && <div className="flex justify-end"><div className="text-ink max-w-[84%] rounded-xl rounded-tr-sm bg-[#d5eee6] px-3 py-2 text-[0.9375rem] break-words opacity-70">{m.variables}</div></div>}
        {m.isPending && <p role="status" className="text-muted px-1 text-[0.8125rem]">{c.busy}</p>}
        {m.error && (
          <div role="alert" className="bg-red-soft text-red flex items-center justify-between gap-2 rounded-md px-3 py-2 text-[0.8125rem]">{m.error.message}<button className="font-medium underline" onClick={() => m.mutate(m.variables)}>Try again</button></div>
        )}
      </div>
      {chat.opted_out ? (
        <p className="border-line bg-paper text-muted border-t px-4 py-4 text-center">{c.stopped}</p>
      ) : (
        <div className="border-line bg-paper border-t">
          {!m.isPending && chat.hint && <div className="px-3 pt-3"><Controls key={count} chat={chat} send={send} /></div>}
          {chat.with_human && <p className="text-muted px-4 pt-2 text-xs">{c.human}</p>}
          <form className="flex items-center gap-2 p-3" onSubmit={(e) => { e.preventDefault(); send(text) }}>
            <input aria-label={c.place} placeholder={c.place} value={text} maxLength={2000} onChange={(e) => setText(e.target.value)} className="field h-11 rounded-full px-4 text-base" />
            <button aria-label={c.send} disabled={!text.trim() || m.isPending} className="bg-teal hover:bg-teal-2 grid size-11 shrink-0 place-items-center rounded-full text-white disabled:opacity-40"><Send size={18} /></button>
          </form>
        </div>
      )}
    </div>
  )
}

export function ChatPage() {
  const { id = '' } = useParams()
  return (
    <main className="bg-paper-2 flex h-dvh justify-center">
      <h1 className="sr-only">Your delivery chat</h1>
      <ChatPanel id={id} className="h-full w-full max-w-xl sm:shadow-lg" />
    </main>
  )
}
