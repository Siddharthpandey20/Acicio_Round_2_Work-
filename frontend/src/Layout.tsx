import { useQueryClient } from '@tanstack/react-query'
import { ArrowUpRight, BarChart3, LayoutDashboard, ListFilter, LogOut, MessagesSquare, Settings2 } from 'lucide-react'
import { Suspense, useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router'
import { ApiError, api, useOverview, useSession, useSystem } from './api'
import { since } from './labels'
import { Button, Failed, Skeleton, Wordmark, cx } from './ui'

const NAV = [
  { to: '/', label: 'Overview', icon: LayoutDashboard },
  { to: '/queue', label: 'Queue', icon: ListFilter },
  { to: '/analytics', label: 'Analytics', icon: BarChart3 },
  { to: '/settings', label: 'Settings', icon: Settings2 },
]

function SignIn({ onDone }: { onDone: () => void }) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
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
    <main className="mx-auto grid min-h-dvh w-full max-w-4xl content-center gap-10 px-5 py-10 md:grid-cols-[1fr_20rem] md:items-center md:gap-16">
      <div>
        <Wordmark dark />
        <h1 className="text-ink mt-8 max-w-md text-2xl leading-snug font-semibold tracking-[-0.01em]">Failed deliveries, settled with the customer before the parcel turns back.</h1>
        <p className="mt-3 max-w-md">The agent writes to the customer in English, Hindi, Hinglish or Tamil, agrees one change, and reports it only after the TMS accepts it.</p>
        <Link to="/demo" className="border-line-2 bg-card text-ink hover:border-ink-3 mt-6 inline-flex h-10 items-center gap-2 rounded-md border px-4 font-medium"><MessagesSquare size={16} /> Chat as a customer</Link>
        <p className="text-muted mt-2 text-[0.8125rem]">Open to everyone. Uses a test parcel in the TMS sandbox.</p>
      </div>
      <form onSubmit={submit} className="border-line bg-card rounded-lg border p-6">
        <h2 className="text-ink text-base font-semibold">Operator sign-in</h2>
        <label className="mt-4 block"><span className="text-ink mb-1 block font-medium">Your name</span>
          <input className="field" name="name" required maxLength={40} autoComplete="name" /></label>
        <p className="text-muted mt-1 text-xs">Recorded with everything you change.</p>
        <label className="mt-3 block"><span className="text-ink mb-1 block font-medium">Desk passcode</span>
          <input className="field" name="passcode" type="password" required maxLength={200} autoComplete="current-password" /></label>
        {error && <p role="alert" className="text-red mt-3">{error}</p>}
        <Button type="submit" variant="primary" busy={busy} className="mt-4 w-full">Sign in</Button>
      </form>
    </main>
  )
}

function Health() {
  const { data } = useSystem()
  if (!data) return null
  const { tms, llm } = data
  const [tmsOk, tmsText] = !tms.connected
    ? [false, 'TMS key not set']
    : !tms.live
      ? [false, 'Local test TMS, not live']
      : tms.error
        ? [false, 'TMS not answering, retrying']
        : [true, tms.last_full_pass_at ? `TMS read ${since(tms.last_full_pass_at)}` : 'Reading NDRs from the TMS']
  const [llmOk, llmText] = !llm.provider ? [null, 'Replies by rules only'] : llm.paused ? [false, 'Language model paused, rules working'] : llm.verified ? [true, 'Language model answering'] : [null, 'Language model not used yet']
  return (
    <ul className="space-y-1 text-xs text-white/75">
      {([[tmsOk, tmsText], [llmOk, llmText]] as const).map(([ok, text]) => (
        <li key={text} className="flex items-center gap-2"><span className={cx('size-1.5 shrink-0 rounded-full', ok === null ? 'bg-white/40' : ok ? 'bg-teal-bright' : 'bg-amber-mark')} /> {text}</li>
      ))}
    </ul>
  )
}

export function Layout() {
  const queries = useQueryClient()
  const { data, error, isPending, refetch } = useSession()
  if (error instanceof ApiError && error.status === 401) return <SignIn onDone={() => queries.resetQueries()} />
  if (isPending) return null
  if (!data) return <main className="mx-auto max-w-lg p-6"><Failed error={error as Error} retry={refetch} /></main>
  return <Desk name={data.name} />
}

function Desk({ name }: { name: string }) {
  const queries = useQueryClient()
  const { pathname } = useLocation()
  const { data } = useOverview('pilot')
  const page = NAV.find((n) => n.to !== '/' && pathname.startsWith(n.to))?.label ?? (pathname.startsWith('/shipments/') ? pathname.split('/')[2] : 'Overview')
  useEffect(() => { document.title = `${page} · Rescue Desk` }, [page])
  const signOut = async () => {
    await api('/ops/logout', { method: 'POST' }).catch(() => {})
    queries.clear()
    queries.resetQueries({ queryKey: ['session'] })
    location.assign('/')
  }
  return (
    <div className="lg:grid lg:min-h-dvh lg:grid-cols-[13.5rem_minmax(0,1fr)]">
      <a href="#main" className="bg-ink sr-only z-50 rounded px-3 py-2 text-white focus:not-sr-only focus:fixed focus:top-2 focus:left-2">Skip to content</a>
      <aside className="bg-ink sticky top-0 z-30 text-white lg:flex lg:h-dvh lg:flex-col">
        <div className="flex items-center justify-between px-4 pt-3 lg:pt-5 lg:pb-5">
          <NavLink to="/"><Wordmark /></NavLink>
          <button type="button" className="flex items-center gap-1.5 text-xs text-white/75 lg:hidden" onClick={signOut}>Sign out <LogOut size={13} /></button>
        </div>
        <nav aria-label="Main" className="flex gap-0.5 overflow-x-auto px-2 py-2 sm:gap-1 lg:flex-col lg:py-0">
          {NAV.map(({ to, label, icon: Icon }) => {
            const active = to === '/' ? pathname === '/' : pathname.startsWith(to) || (to === '/queue' && pathname.startsWith('/shipments'))
            return (
              <NavLink
                key={to}
                to={to}
                aria-current={active ? 'page' : undefined}
                className={cx('flex shrink-0 items-center gap-2.5 rounded-md px-2.5 py-2 whitespace-nowrap transition-colors', active ? 'bg-white/12 font-medium text-white' : 'text-white/75 hover:bg-white/6 hover:text-white')}
              >
                <Icon size={16} strokeWidth={1.9} className="max-sm:hidden" /> {label}
                {to === '/queue' && !!data?.needs_human && (
                  <span title="Conversations that need the desk" className="bg-amber-soft text-amber ml-auto rounded px-1.5 text-xs font-semibold">{data.needs_human.toLocaleString('en-IN')}</span>
                )}
              </NavLink>
            )
          })}
          <a href="/demo" target="_blank" rel="noreferrer" className="flex shrink-0 items-center gap-2.5 rounded-md px-2.5 py-2 whitespace-nowrap text-white/75 hover:bg-white/6 hover:text-white">
            <MessagesSquare size={16} strokeWidth={1.9} className="max-sm:hidden" /> Customer demo <ArrowUpRight size={13} className="text-white/50 lg:ml-auto" />
          </a>
        </nav>
        <div className="mt-auto hidden border-t border-white/10 px-4 py-4 lg:block">
          <Health />
          <div className="mt-3 flex items-center justify-between gap-2">
            <span className="truncate font-medium">{name}</span>
            <button type="button" onClick={signOut} className="flex shrink-0 items-center gap-1.5 text-xs text-white/75 hover:text-white">Sign out <LogOut size={13} /></button>
          </div>
        </div>
      </aside>

      <main id="main" key={pathname} className="rise mx-auto w-full max-w-[90rem] min-w-0 px-4 py-5 sm:px-6 lg:px-8 lg:py-7">
        <Suspense fallback={<Skeleton className="h-96" />}>
          <Outlet />
        </Suspense>
      </main>
    </div>
  )
}
