import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Mic, Phone, PhoneOff, Send, Volume2, VolumeX } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api, type CallRecord, type Trace } from './api'
import { ACTION, clock } from './labels'
import { slotText } from './parts'
import { Said } from './trace'
import { Button, Logo, More, cx } from './ui'

export const REHEARSAL = 'Rehearsal in the browser, no phone call is placed'

interface Answer { say: string[]; locale: string; end: boolean; next: number; keys: boolean }
interface Heard { n: number; speech?: string; digits?: string }
interface Caption { who: 'agent' | 'customer'; text: string; lang?: string }

/** The browser's own speech recognition. TypeScript has no type for it yet. */
interface Listener {
  lang: string; interimResults: boolean
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null
  onerror: ((e: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void; abort(): void
}
const Recogniser = (window as unknown as Record<string, (new () => Listener) | undefined>).SpeechRecognition ?? (window as unknown as Record<string, (new () => Listener) | undefined>).webkitSpeechRecognition
const synth: SpeechSynthesis | undefined = window.speechSynthesis
const LANGUAGE: Record<string, string> = { en: 'English', hi: 'Hindi', ta: 'Tamil' }

const voiceFor = (all: SpeechSynthesisVoice[], locale: string) => {
  const tag = (v: SpeechSynthesisVoice) => v.lang.replace('_', '-').toLowerCase()
  return all.find((v) => tag(v) === locale.toLowerCase()) ?? all.find((v) => tag(v).split('-')[0] === locale.split('-')[0])
}

/** Reads the agent's lines aloud. Without a voice for the language it stays silent and the captions carry the call. */
function useVoice() {
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>(() => synth?.getVoices() ?? [])
  const [muted, setMuted] = useState(false)
  const [speaking, setSpeaking] = useState(false)
  const quiet = () => { synth?.cancel(); setSpeaking(false) }
  useEffect(() => {
    const load = () => setVoices(synth?.getVoices() ?? [])
    synth?.addEventListener?.('voiceschanged', load)
    return () => { synth?.removeEventListener?.('voiceschanged', load); synth?.cancel() }
  }, [])
  const speak = (lines: string[], locale: string) => {
    const voice = voiceFor(synth?.getVoices() ?? [], locale)
    quiet()
    if (muted || !synth || !voice) return
    // Sentence by sentence: some browsers cut off a long text after 15 seconds.
    const parts = lines.flatMap((l) => l.split(/(?<=[.?!।])\s+/)).filter(Boolean)
    parts.forEach((text, i) => {
      const u = new SpeechSynthesisUtterance(text)
      u.voice = voice
      u.lang = locale
      if (i === 0) u.onstart = () => setSpeaking(true)
      if (i === parts.length - 1) u.onend = () => setSpeaking(false)
      u.onerror = () => setSpeaking(false)
      synth.speak(u)
    })
  }
  return { speak, quiet, speaking, muted, mute: () => { if (!muted) quiet(); setMuted(!muted) }, has: (locale: string) => !!voiceFor(voices, locale) }
}

const END: Record<string, string> = {
  completed: 'The call ended', declined: 'You declined the call', no_answer: 'Nobody picked up', unknown: 'The call ended', failed: 'The call could not be connected', machine: 'A machine answered',
}
const RESULT: Record<string, string> = { accepted: 'accepted by the TMS', rejected: 'refused by the TMS', pending: 'not confirmed by the TMS yet', superseded: 'dropped, a newer failure replaced it' }

/** What the call changed, read from the TMS receipts and never from what was said. */
const changes = (trace: Trace | undefined, call: CallRecord | undefined) => call ? (trace?.receipts ?? []).filter((r) => r.created_at >= call.at && (!call.ended_at || r.created_at <= call.ended_at)) : []

function Outcome({ trace, call, close }: { trace?: Trace; call?: CallRecord; close: () => void }) {
  const button = useRef<HTMLButtonElement>(null)
  const done = changes(trace, call)
  useEffect(() => button.current?.focus(), [])
  return (
    <div className="border-t border-white/15 p-4 sm:p-5">
      <div role="status">
        <p className="sign text-xl">{END[call?.ended_at ? call.status : 'completed']}</p>
        {!call?.ended_at ? <p className="mt-1 text-sm text-white/75">Reading the record…</p> : (
          <>
            {done.length ? <ul className="mt-1">{done.map((r) => <li key={r.id}>{ACTION[r.kind]}{r.kind === 'reattempt' && `, ${slotText(r.requested)}`}: {RESULT[r.status]}</li>)}</ul> : <p className="mt-1">Nothing was changed on this call.</p>}
            <p className="mt-1 text-sm text-white/75">Next: {trace!.next_action.toLowerCase()}. {trace!.state === 'OPTED_OUT' ? 'The chat is stopped too.' : 'The chat goes on with the same facts.'}</p>
          </>
        )}
      </div>
      <button ref={button} type="button" onClick={close} className="bg-sign text-ink hover:bg-sign-2 mt-4 h-11 w-full rounded-md font-semibold">Back to the chat</button>
    </div>
  )
}

/** The call as the customer's phone would show it. It runs the same flow as a phone line would, on a demo parcel only. */
export function CallPanel({ id, item, trace, suggest, onChange, close }: { id: string; item?: string; trace?: Trace; suggest: string[]; onChange: () => void; close: () => void }) {
  const [phase, setPhase] = useState<'ringing' | 'live' | 'ended'>('ringing')
  const [lines, setLines] = useState<Caption[]>([])
  const [at, setAt] = useState<Answer | null>(null)
  const [text, setText] = useState('')
  const [hearing, setHearing] = useState<string | null>(null)
  const [trouble, setTrouble] = useState('')
  const voice = useVoice()
  const queries = useQueryClient()
  const listener = useRef<Listener | null>(null)
  const over = useRef(false)
  const here = useRef(true)
  const log = useRef<HTMLDivElement>(null)
  const first = useRef<HTMLButtonElement>(null)
  const typed = useRef<HTMLInputElement>(null)
  const path = `/voice/browser/calls/${id}`

  const hush = () => { const l = listener.current; listener.current = null; l?.abort(); setHearing(null) }
  const took = (a: Answer) => {
    if (over.current) return // hung up while the agent was thinking
    setAt(a)
    setLines((l) => [...l, ...a.say.map((x): Caption => ({ who: 'agent', text: x, lang: a.locale }))])
    voice.speak(a.say, a.locale)
    if (a.end) { over.current = true; setPhase('ended') } else setPhase('live')
    onChange()
  }
  const answer = useMutation({ mutationFn: () => api<Answer>(`${path}/answer`, { method: 'POST' }), onSuccess: took })
  const turn = useMutation({ mutationFn: (h: Heard) => api<Answer>(`${path}/turn`, { body: h }), onSuccess: took })
  const end = useMutation({ mutationFn: (declined: boolean) => api(`${path}/end`, { body: { declined } }), onSettled: onChange })
  const stop = (declined: boolean) => { over.current = true; hush(); voice.quiet(); setPhase('ended'); end.mutate(declined) }

  const busy = turn.isPending

  // Leaving the chat hangs up. The check waits a moment because React mounts twice in development.
  useEffect(() => {
    here.current = true
    first.current?.focus()
    return () => {
      here.current = false
      listener.current?.abort()
      setTimeout(() => { if (!here.current && !over.current) { over.current = true; void api(`${path}/end`, { body: { declined: false } }).catch(() => {}).finally(() => queries.invalidateQueries({ queryKey: ['trace'] })) } })
    }
  }, [path, queries])
  // The newest caption stays in view, also when the controls below grow and leave less room.
  useEffect(() => {
    const el = log.current
    if (!el) return
    const down = () => el.scrollTo({ top: el.scrollHeight })
    down()
    const watch = new ResizeObserver(down)
    watch.observe(el)
    return () => watch.disconnect()
  }, [lines.length, hearing, busy, phase])
  useEffect(() => { if (phase === 'live') typed.current?.focus({ preventScroll: true }) }, [phase])

  const send = (h: Omit<Heard, 'n'>, shown: string) => {
    if (!at || busy || over.current) return
    hush(); voice.quiet(); setTrouble(''); setText('')
    setLines((l) => [...l, { who: 'customer', text: shown, lang: at.locale }])
    turn.mutate({ n: at.next, ...h })
  }
  const listen = () => {
    if (hearing !== null) return hush()
    if (!Recogniser || !at) return
    voice.quiet(); setTrouble('')
    const l = new Recogniser()
    l.lang = at.locale
    l.interimResults = true
    l.onresult = (e) => {
      const said = Array.from(e.results).map((r) => r[0].transcript).join(' ').trim()
      if (listener.current !== l) return
      if (e.results[e.results.length - 1].isFinal && said) send({ speech: said }, said)
      else setHearing(said)
    }
    l.onerror = (e) => { if (listener.current === l) setTrouble(e.error === 'not-allowed' || e.error === 'service-not-allowed' ? 'The browser did not allow the microphone. Type your answer.' : e.error === 'no-speech' ? 'Nothing was heard. Try again or type.' : 'Speech recognition did not work. Type your answer.') }
    l.onend = () => { if (listener.current === l) { listener.current = null; setHearing(null) } }
    listener.current = l
    setHearing('')
    try { l.start() } catch { hush(); setTrouble('Speech recognition did not work. Type your answer.') }
  }
  const failed = phase !== 'ended' && (answer.error ?? turn.error)
  const key = (digit: string, label: string, on = true) => (
    <button key={digit} type="button" disabled={!on || busy} onClick={() => send({ digits: digit }, `Pressed ${digit}`)} className="flex h-11 items-center justify-center gap-2 rounded-md border border-white/30 text-sm transition-colors hover:not-disabled:border-white hover:not-disabled:bg-white/10 disabled:opacity-45">
      <span className="sign text-lg">{digit}</span>{label}
    </button>
  )
  const small = 'grid size-11 shrink-0 place-items-center rounded-md border border-white/30 hover:border-white hover:bg-white/10'
  return (
    <section aria-label="Call rehearsal" className="on-ink bg-ink absolute inset-0 z-20 flex flex-col text-white">
      <p className="border-b border-white/15 px-4 py-2 text-center text-sm text-white/85">{REHEARSAL}</p>
      {phase === 'ringing' ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-8 p-6 text-center">
          <div><span className="ring mx-auto mb-5 grid size-20 place-items-center rounded-2xl"><Logo size={64} /></span><p role="status" className="sign text-[1.75rem] leading-8">Dellivery is calling</p><p className="mt-1 text-white/75">{item ? `About your order: ${item}` : 'About your order'}</p></div>
          <div className="grid w-full max-w-72 grid-cols-2 gap-3">
            <Button variant="stop" className="h-12" disabled={answer.isPending} onClick={() => stop(true)}><PhoneOff size={17} /> Decline</Button>
            <button ref={first} type="button" disabled={answer.isPending} onClick={() => answer.mutate()} className="bg-sign text-ink hover:bg-sign-2 inline-flex h-12 items-center justify-center gap-1.5 rounded-md font-semibold disabled:opacity-60"><Phone size={17} /> {answer.isPending ? 'Connecting' : 'Answer'}</button>
          </div>
          {failed && <p role="alert" className="text-sm text-[#ff9d92]">{failed.message}</p>}
        </div>
      ) : (
        <>
          <div className="flex items-center gap-3 px-4 py-3">
            <Logo size={34} />
            <div className="min-w-0 flex-1 leading-tight"><p className="sign text-lg">{phase === 'ended' ? 'Call with Dellivery' : 'On the call with Dellivery'}</p><p className="text-xs text-white/75">{at && !voice.has(at.locale) ? `This browser has no ${LANGUAGE[at.locale.split('-')[0]]} voice. Read the captions.` : voice.speaking ? 'The agent is speaking' : 'Captions'}</p></div>
            {at && voice.has(at.locale) && <button type="button" aria-label="Mute the agent" aria-pressed={voice.muted} title={voice.muted ? 'Voice is off' : 'Voice is on'} onClick={voice.mute} className={small}>{voice.muted ? <VolumeX size={18} /> : <Volume2 size={18} />}</button>}
            {phase === 'live' && <Button variant="stop" className="h-11" onClick={() => stop(false)}><PhoneOff size={16} /> Hang up</Button>}
          </div>
          <div ref={log} role="log" aria-label="Captions" tabIndex={0} className="flex min-h-0 flex-1 flex-col gap-2.5 overflow-y-auto px-4 pb-4">
            {lines.map((l, i) => <p key={i} lang={l.lang} className={cx('rise w-fit max-w-[88%] rounded-lg px-3 py-2 text-[0.9375rem] leading-relaxed break-words', l.who === 'agent' ? 'bg-white/12' : 'bg-sign-soft text-ink ml-auto')}><span className="sr-only">{l.who === 'agent' ? 'Agent: ' : 'You: '}</span>{l.text}</p>)}
            {!!hearing && <p lang={at?.locale} className="bg-sign-soft/80 text-ink ml-auto w-fit max-w-[88%] rounded-lg px-3 py-2 italic">{hearing}</p>}
            {busy && <p role="status" className="flex items-center gap-2.5 text-sm text-white/75"><span className="dots flex gap-1" aria-hidden="true"><i /><i /><i /></span>The agent is checking</p>}
            {!lines.length && phase === 'ended' && <p className="m-auto max-w-64 text-center text-white/75">Nothing was said. A customer is called once for each failed delivery.</p>}
          </div>
          {phase === 'ended' ? <Outcome trace={trace} call={trace?.calls.find((c) => c.id === id)} close={close} /> : (
            <div className="space-y-3 border-t border-white/15 p-4">
              {failed && <div role="alert" className="flex items-center justify-between gap-3 text-sm text-[#ff9d92]">{failed.message}{turn.variables && <button type="button" className="font-medium underline" onClick={() => turn.mutate(turn.variables!)}>Try again</button>}</div>}
              {trouble && <p role="alert" className="text-sm text-[#ff9d92]">{trouble}</p>}
              {!at?.keys && <div className="flex flex-wrap gap-2">{suggest.map((s) => <button key={s} type="button" disabled={busy} onClick={() => send({ speech: s }, s)} className="rounded-full border border-white/30 px-3 py-1.5 text-left text-sm hover:border-white disabled:opacity-45">{s}</button>)}</div>}
              <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim()) send({ speech: text.trim() }, text.trim()) }}>
                {Recogniser && <button type="button" aria-label={hearing === null ? 'Speak your answer' : 'Stop listening'} aria-pressed={hearing !== null} title="The browser's speech service hears what you say" disabled={busy} onClick={listen} className={cx(small, 'disabled:opacity-45', hearing !== null && 'bg-white text-ink hover:bg-white')}><Mic size={18} /></button>}
                <input ref={typed} aria-label="Say something" placeholder={hearing !== null ? 'Listening…' : Recogniser ? 'Speak, or type what you say' : 'Type what you would say'} value={text} maxLength={1000} onChange={(e) => setText(e.target.value)} className="field h-11 min-w-0 flex-1" />
                <button aria-label="Say it" disabled={!text.trim() || busy} className={cx(small, 'disabled:opacity-45')}><Send size={18} /></button>
              </form>
              <div role="group" aria-label="Keypad" className="grid grid-cols-4 gap-2">{key('1', 'Yes', at?.keys)}{key('2', 'No', at?.keys)}{key('0', 'Person')}{key('9', 'Stop')}</div>
            </div>
          )}
        </>
      )}
    </section>
  )
}

/** The call in the agent's record, with the same messages the chat shows. */
export const CallEntry = ({ call }: { call: CallRecord }) => (
  <div className="border-line-2 mb-4 rounded-lg border px-4 py-3">
    <div className="flex items-baseline justify-between gap-3"><h3 className="flex items-center gap-1.5 font-semibold"><Phone size={14} aria-hidden="true" /> Call after no reply</h3><time className="text-muted text-xs">{clock(call.at)}</time></div>
    <p className="text-muted text-sm">{call.line === 'browser' && `${REHEARSAL}. `}{call.ended_at ? `${END[call.status] ?? 'The call ended'}.` : call.status === 'ringing' ? 'Ringing.' : 'On the call now.'}</p>
    {call.messages.length > 0 && <More className="mt-1.5" label={`${call.messages.length} ${call.messages.length === 1 ? 'message' : 'messages'} on the call`}><div className="space-y-2">{call.messages.map((m) => <Said key={m.id} who={m.sender}>{m.text}</Said>)}</div></More>}
  </div>
)
