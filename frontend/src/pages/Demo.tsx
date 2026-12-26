import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { Link } from 'react-router'
import { api, type Chat, type Lang, type Trace } from '../api'
import { Decisions, Receipts } from '../insight'
import { LANG, REASON } from '../labels'
import { Button, Empty, Section, Tabs, Wordmark, cx } from '../ui'
import { ChatPanel } from './Chat'

const IDEAS: Record<string, string[]> = {
  CUSTOMER_NOT_REACHABLE: ['kal nahi, parso shaam ko aana', 'Sunday morning please', 'give me 20% off and I will take it'],
  ADDRESS_ISSUE: ['Flat 4, Rose Villa, near City Mall, 560034', 'गली 3, मकान 21, हनुमान मंदिर के पास, 800016', 'My pincode is 999999'],
  COD_NOT_READY: ['Cash nahi hai, UPI chalega?', 'I already paid', 'பணம் இல்லை, நாளை மாலை வாங்க'],
  CUSTOMER_REFUSED: ['I never ordered this', 'வேண்டாம், திருப்பி அனுப்புங்கள்', "Don't cancel it, come in the evening"],
  FUTURE_DELIVERY_REQUESTED: ['நாளை மறுநாள் காலை', 'next week', 'STOP'],
}

/** Public. A test parcel from the TMS sandbox, seen from both sides. */
export default function Demo() {
  const [reason, setReason] = useState('CUSTOMER_NOT_REACHABLE')
  const [language, setLanguage] = useState<Lang>('hinglish')
  const [id, setId] = useState<string | null>(null)
  const [tab, setTab] = useState<'decisions' | 'receipts'>('decisions')
  const queries = useQueryClient()
  const chat = useRef<HTMLDivElement>(null)
  const start = useMutation({
    mutationFn: () => api<{ conversation_id: string }>('/chat/demo', { body: { reason, language } }),
    onSuccess: (r) => { setId(r.conversation_id); requestAnimationFrame(() => chat.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })) },
  })
  const say = useMutation({
    mutationFn: (text: string) => api<Chat>(`/chat/${id}/messages`, { body: { text } }),
    onSuccess: (d) => { queries.setQueryData(['chat', id], d); queries.invalidateQueries({ queryKey: ['trace', id] }) },
  })
  const { data: trace } = useQuery({ queryKey: ['trace', id], queryFn: () => api<Trace>(`/chat/${id}/trace`), enabled: !!id, refetchInterval: 4_000 })
  const written = trace?.receipts.filter((r) => r.status === 'accepted').length ?? 0

  return (
    <div className="bg-card flex min-h-dvh flex-col lg:h-dvh">
      <header className="border-line bg-paper border-b">
        <div className="flex items-center justify-between px-4 py-2.5 sm:px-6">
          <Link to="/demo"><Wordmark /></Link>
          <Link to="/" className="text-ink font-medium hover:underline">Operator sign-in</Link>
        </div>
      </header>
      <main className="grid min-h-0 flex-1 lg:grid-cols-[17rem_minmax(20rem,28rem)_minmax(0,1fr)]">
          <div className="px-4 py-5 sm:px-6 lg:overflow-y-auto">
            <h1 className="text-ink text-lg font-semibold">Chat as a customer</h1>
            <p className="text-muted mt-1 text-[0.8125rem]">Each chat creates a test parcel in the TMS sandbox, and every booking is really written there. This is a web chat, not a WhatsApp connection.</p>
            <form className="mt-5 space-y-3" onSubmit={(e) => { e.preventDefault(); start.mutate() }}>
              <label className="block"><span className="text-ink mb-1 block font-medium">Why it failed</span>
                <select className="field" value={reason} onChange={(e) => setReason(e.target.value)}>{Object.entries(REASON).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
              </label>
              <label className="block"><span className="text-ink mb-1 block font-medium">Customer's language</span>
                <select className="field" value={language} onChange={(e) => setLanguage(e.target.value as Lang)}>{Object.entries(LANG).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
              </label>
              <Button type="submit" variant="primary" busy={start.isPending} className="w-full">{start.isPending ? 'Creating the parcel…' : id ? 'Start a new chat' : 'Start chat'}</Button>
              {start.error && <p role="alert" className="text-red">{start.error.message}</p>}
            </form>
            <p className="text-ink mt-5 mb-1.5 font-medium">{id ? 'Send one of these, or type your own' : 'Things to try'}</p>
            <ul className="space-y-1.5">
              {IDEAS[reason].map((t) => (
                <li key={t}><button type="button" disabled={!id || say.isPending} onClick={() => say.mutate(t)} className="border-line enabled:hover:border-ink-3 enabled:hover:bg-paper disabled:text-muted w-full rounded-md border px-2.5 py-1.5 text-left text-[0.8125rem]">{t}</button></li>
              ))}
            </ul>
            {say.error && <p role="alert" className="text-red mt-2">{say.error.message}</p>}
          </div>
          <div ref={chat} className={cx('border-line min-h-0 border-x max-lg:border-y', id ? 'h-[min(44rem,85dvh)] lg:h-full' : 'bg-paper grid place-items-center max-lg:hidden')}>
            {id ? <ChatPanel key={id} id={id} className="h-full" /> : <Empty title="No chat open yet">Choose why the delivery failed and a language, then start the chat. You can switch language at any time.</Empty>}
          </div>
          <Section className="min-h-0 px-4 py-5 sm:px-6 lg:overflow-y-auto" title="What the agent did" note={trace ? `Next: ${trace.next_action.toLowerCase()}` : 'Each message you send is explained here.'}>
            {trace && (
              <>
                <div className="border-line mb-4 border-b"><Tabs label="Agent record" value={tab} onChange={setTab} items={[{ key: 'decisions', label: 'Decisions', count: trace.decisions.length }, { key: 'receipts', label: 'TMS receipts', count: written }]} /></div>
                {tab === 'decisions' ? <Decisions items={trace.decisions} /> : <Receipts items={trace.receipts} />}
              </>
            )}
          </Section>
      </main>
    </div>
  )
}
