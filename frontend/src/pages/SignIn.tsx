import { ArrowRight } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api } from '../api'
import { Button, Wordmark, buttonClass } from '../ui'

/** Shown in place of any desk page until someone signs in. The address stays, so they land where they meant to go. */
export function SignIn({ onDone }: { onDone: () => void }) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { document.title = 'Sign in · Rescue Desk' }, [])
  const submit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const body = Object.fromEntries(new FormData(e.currentTarget))
    setBusy(true)
    setError('')
    try {
      await api('/ops/login', { body })
      onDone()
    } catch (err) {
      setError((err as Error).message)
      setBusy(false)
    }
  }
  return (
    <main className="bg-ink grid min-h-dvh grid-rows-[auto_1fr]">
      <div className="on-ink px-5 py-5 sm:px-8"><Link to="/"><Wordmark light /></Link></div>
      <div className="grid place-items-center px-4 pb-16">
        <div className="w-full max-w-sm">
          <div className="centre-line h-1.5" aria-hidden="true" />
          <div className="bg-card rounded-b-xl p-6 sm:p-7">
            <h1 className="sign text-2xl leading-8">Operator sign-in</h1>
            <form onSubmit={submit} className="mt-5">
              <label className="block"><span className="text-ink mb-1 block font-medium">Your name</span><input className="field h-10" name="name" required maxLength={40} autoComplete="name" /></label>
              <p className="text-muted mt-1 text-xs">Recorded with every change you make</p>
              <label className="mt-4 block"><span className="text-ink mb-1 block font-medium">Desk passcode</span><input className="field h-10" name="passcode" type="password" required maxLength={200} autoComplete="current-password" /></label>
              {error && <p role="alert" className="text-bad mt-3">{error}</p>}
              <Button type="submit" variant="sign" busy={busy} className="mt-5 h-10 w-full">Sign in</Button>
            </form>
          </div>
          <div className="on-ink mt-5 flex items-center justify-between gap-3 text-white/75">
            <span>No passcode?</span>
            <Link reloadDocument to="/demo" className={buttonClass('secondary', true)}>Explore the demo <ArrowRight size={14} /></Link>
          </div>
        </div>
      </div>
    </main>
  )
}
