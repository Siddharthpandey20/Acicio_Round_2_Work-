import { useMutation } from '@tanstack/react-query'
import { ArrowUpRight, RotateCcw } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { api, useShipment, type Chat, type Lang } from '../api'
import { LANG, REASON } from '../labels'
import { Button, Empty, PageHead, Section, useToast } from '../ui'
import { ChatPanel } from './Chat'
import { StateTag } from './Overview'
import { Timeline } from './Workspace'

const IDEAS: Record<string, string[]> = {
  CUSTOMER_NOT_REACHABLE: ['kal nahi, parso shaam ko aana', 'Sunday morning please', 'give me 20% off and I will take it'],
  ADDRESS_ISSUE: ['Flat 4, Rose Villa, near City Mall, 56003', 'गली 3, मकान 21, हनुमान मंदिर के पास, 800016', '799001'],
  COD_NOT_READY: ['Cash nahi hai, UPI chalega?', 'I already paid', 'பணம் இல்லை, நாளை மாலை வாங்க'],
  CUSTOMER_REFUSED: ['I never ordered this', 'வேண்டாம், திருப்பி அனுப்புங்கள்', 'Actually I want it, come tomorrow evening'],
  FUTURE_DELIVERY_REQUESTED: ['நாளை மறுநாள் காலை', 'next week', 'STOP'],
}

export default function TryIt() {
  const [reason, setReason] = useState('CUSTOMER_NOT_REACHABLE')
  const [language, setLanguage] = useState<Lang>('hinglish')
  const [id, setId] = useState<string | null>(null)
  const toast = useToast()
  const start = useMutation({
    mutationFn: () => api<{ conversation_id: string }>('/chat/demo', { body: { reason, language } }),
    onSuccess: (r) => setId(r.conversation_id),
    onError: (e) => toast(e.message, 'error'),
  })
  const chat = useQuery({ queryKey: ['chat', id], queryFn: () => api<Chat>(`/chat/${id}`), enabled: !!id })
  const { data: s } = useShipment(chat.data?.awb)

  return (
    <>
      <PageHead title="Try as customer" sub="Open a real pilot shipment as its customer and watch the desk side react. This is a web chat in the style of a messaging app, not a WhatsApp connection." />
      <div className="grid items-start gap-5 lg:grid-cols-[15rem_minmax(20rem,26rem)_minmax(0,1fr)]">
        <Section title="Shipment to open">
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); start.mutate() }}>
            <label className="block"><span className="text-ink mb-1 block font-medium">Why it failed</span>
              <select className="field" value={reason} onChange={(e) => setReason(e.target.value)}>{Object.entries(REASON).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
            </label>
            <label className="block"><span className="text-ink mb-1 block font-medium">First message in</span>
              <select className="field" value={language} onChange={(e) => setLanguage(e.target.value as Lang)}>{Object.entries(LANG).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
            </label>
            <Button type="submit" variant="primary" busy={start.isPending} className="w-full">{id ? <><RotateCcw size={14} /> Open another</> : 'Open chat'}</Button>
          </form>
          <p className="text-ink mt-5 mb-1 font-medium">Things to say</p>
          <ul className="text-muted space-y-1 text-[0.8125rem]">{IDEAS[reason].map((t) => <li key={t}>{t}</li>)}</ul>
        </Section>
        <div className="border-line bg-card h-[min(44rem,calc(100dvh-9rem))] overflow-hidden rounded-lg border">
          {id ? <ChatPanel key={id} id={id} className="h-full" /> : <Empty title="No chat open">Choose why the delivery failed and a language. You can switch language at any point in the chat.</Empty>}
        </div>
        <Section
          title="What the desk sees"
          note={s ? <span className="mt-1 flex flex-wrap items-center gap-2"><StateTag state={s.state} takeover={s.takeover} /> Next: {s.next_action}</span> : 'The live timeline appears here'}
          action={s && <Link to={`/shipments/${s.awb}`} className="text-teal inline-flex items-center gap-1 font-medium hover:underline">Open shipment <ArrowUpRight size={14} /></Link>}
        >
          <div className="mt-2 max-h-[36rem] overflow-y-auto">{s && <Timeline events={[...s.timeline].reverse()} />}</div>
        </Section>
      </div>
    </>
  )
}
