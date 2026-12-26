import { useQueryClient } from '@tanstack/react-query'
import { ArrowUpRight, BarChart3, BookOpenCheck, FlaskConical, LayoutDashboard, Lightbulb, ListFilter, LogOut, MessagesSquare, Search, Settings2 } from 'lucide-react'
import { Suspense, useEffect, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { ApiError, api, useOverview, useSession, useSystem } from './api'
import { num, since } from './labels'
import { Button, Failed, Skeleton, Wordmark, cx } from './ui'

const NAV = [
  { to: '/', label: 'Overview', icon: LayoutDashboard },
  { to: '/queue', label: 'Queue', icon: ListFilter },
  { to: '/intelligence', label: 'Recovery Intelligence', icon: Lightbulb },
  { to: '/analytics', label: 'Analytics', icon: BarChart3 },
  { to: '/lab', label: 'Agent Lab', icon: FlaskConical },
  { to: '/playbooks', label: 'Playbooks', icon: BookOpenCheck },
  { to: '/studio', label: 'FDE Studio', icon: Settings2 },
]

const STORY: { who: string; text: string; lang?: string; end?: boolean }[] = [
  { who: 'Courier', text: 'Phone switched off, no answer at door' },
  { who: 'Customer', text: 'kal nahi, parso shaam ko aana', lang: 'hi-Latn' },
  { who: 'Agent', text: 'Monday, 28 Dec, shaam. Kya yeh sahi hai?', lang: 'hi-Latn' },
  { who: 'Customer', text: 'Haan, sahi hai', lang: 'hi-Latn' },
  { who: 'TMS', text: 'Re-attempt accepted. Only now is the customer told.', end: true },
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
    <main className="grid min-h-dvh lg:grid-cols-[minmax(0,1.25fr)_minmax(26rem,1fr)]">
      <div className="bg-ink flex flex-col px-6 py-8 text-white sm:px-12 lg:px-16 lg:py-12">
        <Wordmark light />
        <div className="my-auto max-w-xl py-10">
          <h1 className="text-[1.75rem] leading-[1.2] font-semibold tracking-[-0.02em] text-balance sm:text-[2.125rem]">Failed deliveries, settled with the customer before the parcel turns back.</h1>
          <p className="mt-4 max-w-md text-[0.9375rem] leading-relaxed text-white/75">The agent writes in English, Hindi, Hinglish or Tamil, agrees one exact change, and reports it only after Dellivery's TMS accepts it.</p>
          <figure className="mt-9 max-w-md max-sm:hidden">
            <ol>
              {STORY.map((s, i) => (
                <li key={i} className="relative grid grid-cols-[14px_5rem_minmax(0,1fr)] items-baseline gap-3 pb-4 last:pb-0">
                  {i < STORY.length - 1 && <span aria-hidden="true" className="absolute top-3 left-[6px] h-full w-0.5 bg-white/30" />}
                  <span aria-hidden="true" className={cx('relative z-10 size-3.5 translate-y-0.5 rounded-full border-2', s.end ? 'border-teal-bright bg-teal-bright' : i ? 'border-white bg-white' : 'bg-ink border-white')} />
                  <span className="text-[0.8125rem] text-white/65">{s.who}</span>
                  <span lang={s.lang}>{s.text}</span>
                </li>
              ))}
            </ol>
            <figcaption className="mt-4 text-xs text-white/65">Example of one rescue</figcaption>
          </figure>
        </div>
      </div>
      <div className="bg-card grid content-center px-6 py-10 sm:px-12 lg:px-16">
        <div className="mx-auto w-full max-w-sm">
          <h2 className="text-ink text-lg font-semibold">Try it as a customer</h2>
          <p className="text-muted mt-1">Open to everyone. It books on a real test parcel in the TMS sandbox and shows each decision.</p>
          <Link to="/demo" className="bg-teal hover:bg-teal-2 mt-4 flex h-11 items-center justify-center gap-2 rounded-md px-4 font-medium text-white transition-colors"><MessagesSquare size={16} /> Chat as a customer</Link>
          <form onSubmit={submit} className="border-line mt-9 border-t pt-8">
            <h2 className="text-ink text-lg font-semibold">Operator sign-in</h2>
            <label className="mt-4 block"><span className="text-ink mb-1 block font-medium">Your name</span>
              <input className="field h-10" name="name" required maxLength={40} autoComplete="name" /></label>
            <p className="text-muted mt-1 text-xs">Recorded with everything you change.</p>
            <label className="mt-3 block"><span className="text-ink mb-1 block font-medium">Desk passcode</span>
              <input className="field h-10" name="passcode" type="password" required maxLength={200} autoComplete="current-password" /></label>
            {error && <p role="alert" className="text-red mt-3">{error}</p>}
            <Button type="submit" variant="primary" busy={busy} className="mt-5 h-10 w-full">Sign in</Button>
          </form>
        </div>
      </div>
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
  const [llmOk, llmText] = !llm.provider ? [null, 'Replies by rules only'] : llm.paused ? [false, 'Model paused, rules working'] : llm.verified ? [true, 'Language model answering'] : [null, 'Language model not used yet']
  return (
    <ul className="text-muted space-y-1 text-xs">
      {([[tmsOk, tmsText], [llmOk, llmText]] as const).map(([ok, text]) => (
        <li key={text} className="flex items-center gap-2"><span className={cx('size-1.5 shrink-0 rounded-full', ok === null ? 'bg-line-2' : ok ? 'bg-teal' : 'bg-amber-mark')} /> {text}</li>
      ))}
    </ul>
  )
}

/** Finds a shipment from any page. "/" puts the cursor here. */
function Find() {
  const box = useRef<HTMLInputElement>(null)
  const navigate = useNavigate()
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key !== '/' || e.metaKey || e.ctrlKey || (e.target as HTMLElement).closest('input, textarea, select, dialog')) return
      e.preventDefault()
      box.current?.focus()
    }
    addEventListener('keydown', key)
    return () => removeEventListener('keydown', key)
  }, [])
  return (
    <form
      role="search" className="relative mx-3 mb-3 max-lg:hidden"
      onSubmit={(e) => {
        e.preventDefault()
        const q = box.current!.value.trim()
        if (q) navigate(`/queue?${new URLSearchParams({ view: 'all', scope: 'all', q })}`)
        box.current!.value = ''
      }}
    >
      <Search size={14} className="text-faint absolute top-2.5 left-2.5" aria-hidden="true" />
      <input ref={box} aria-label="Find a shipment" placeholder="Find AWB or city" className="field h-8.5 pr-7 pl-8 text-[0.8125rem]" />
      <kbd aria-hidden="true" className="text-faint border-line absolute top-2 right-2 rounded border px-1 font-sans text-2xs">/</kbd>
    </form>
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
  const { pathname, search } = useLocation()
  const nav = useRef<HTMLElement>(null)
  // On a phone the menu is one row that scrolls: keep the current page in it.
  useEffect(() => { nav.current?.querySelector('[aria-current=page]')?.scrollIntoView({ block: 'nearest', inline: 'center' }) }, [pathname])
  const { data } = useOverview('pilot')
  const page = NAV.find((n) => n.to !== '/' && pathname.startsWith(n.to))?.label ?? (pathname.startsWith('/shipments/') ? pathname.split('/')[2] : 'Overview')
  useEffect(() => { document.title = `${page} · Rescue Desk` }, [page])
  const signOut = async () => {
    await api('/ops/logout', { method: 'POST' }).catch(() => {})
    queries.clear()
    queries.resetQueries({ queryKey: ['session'] })
    location.assign('/')
  }
  const view = pathname === '/queue' ? new URLSearchParams(search).get('view') : null
  const views = data && [
    { key: 'desk', label: 'Needs the desk', n: data.needs_human, hot: true },
    { key: 'tms', label: 'TMS unconfirmed', n: data.pending_tms, hot: true },
  ]
  return (
    <div className="lg:grid lg:min-h-dvh lg:grid-cols-[13.5rem_minmax(0,1fr)]">
      <a href="#main" className="bg-ink sr-only z-50 rounded px-3 py-2 text-white focus:not-sr-only focus:fixed focus:top-2 focus:left-2">Skip to content</a>
      <aside className="bg-paper border-line sticky top-0 z-30 max-lg:border-b lg:flex lg:h-dvh lg:flex-col lg:border-r">
        <div className="flex items-center justify-between px-4 pt-3 lg:pt-4 lg:pb-4">
          <NavLink to="/"><Wordmark /></NavLink>
          <button type="button" className="text-muted flex items-center gap-1.5 text-xs lg:hidden" onClick={signOut}>Sign out <LogOut size={13} /></button>
        </div>
        <Find />
        <nav ref={nav} aria-label="Main" className="flex gap-0.5 overflow-x-auto px-2 py-2 lg:flex-col lg:py-0">
          {NAV.map(({ to, label, icon: Icon }) => {
            const active = to === '/' ? pathname === '/' : pathname.startsWith(to) || (to === '/queue' && pathname.startsWith('/shipments'))
            return (
              <div key={to} className="contents">
                <NavLink
                  to={to}
                  aria-current={active ? 'page' : undefined}
                  className={cx('flex shrink-0 items-center gap-2.5 rounded-md px-2.5 py-1.5 whitespace-nowrap transition-colors', active ? 'bg-paper-2 text-ink font-medium' : 'text-body hover:bg-paper-2/60 hover:text-ink')}
                >
                  <Icon size={16} strokeWidth={1.8} className={cx('max-sm:hidden', active ? 'text-ink' : 'text-muted')} /> {label}
                  {to === '/queue' && data && <span className="text-muted ml-auto text-xs max-lg:hidden">{num(data.open)}</span>}
                </NavLink>
                {to === '/queue' && views && (
                  <ul className="border-line-2 mb-1.5 ml-[1.125rem] border-l pl-2 max-lg:hidden">
                    {views.map((v) => (
                      <li key={v.key}><Link to={`/queue?view=${v.key}`} aria-current={view === v.key ? 'page' : undefined} className={cx('flex items-center justify-between rounded-md px-2.5 py-1 text-[0.8125rem]', view === v.key ? 'text-ink font-medium' : 'text-muted hover:text-ink')}>
                        {v.label}<span className={cx('text-xs', v.n > 0 && 'bg-amber-soft text-amber rounded px-1.5 font-semibold')}>{num(v.n)}</span>
                      </Link></li>
                    ))}
                  </ul>
                )}
              </div>
            )
          })}
          <a href="/demo" target="_blank" rel="noreferrer" className="text-body hover:bg-paper-2/60 hover:text-ink flex shrink-0 items-center gap-2.5 rounded-md px-2.5 py-1.5 whitespace-nowrap">
            <MessagesSquare size={16} strokeWidth={1.8} className="text-muted max-sm:hidden" /> Customer demo <ArrowUpRight size={13} className="text-muted lg:ml-auto" />
          </a>
        </nav>
        <div className="border-line mt-auto hidden border-t px-4 py-3.5 lg:block">
          <Health />
          <div className="mt-3 flex items-center justify-between gap-2">
            <span className="text-ink truncate font-medium">{name}</span>
            <button type="button" onClick={signOut} className="text-muted hover:text-ink flex shrink-0 items-center gap-1.5 text-xs">Sign out <LogOut size={13} /></button>
          </div>
        </div>
      </aside>
      <main id="main" key={pathname} className="bg-card min-w-0 max-lg:min-h-dvh">
        <Suspense fallback={<Skeleton className="m-6 h-96" />}>
          <Outlet />
        </Suspense>
      </main>
    </div>
  )
}
