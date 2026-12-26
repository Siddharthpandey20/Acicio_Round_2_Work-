import { useQueryClient } from '@tanstack/react-query'
import { ArrowUpRight, ChartColumn, FlaskConical, Gauge, LayoutList, LogOut, Search, SlidersHorizontal, TowerControl, TrendingUp } from 'lucide-react'
import { Suspense, useEffect, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router'
import { ApiError, api, useOverview, useSession, useSystem } from './api'
import { Command } from './Command'
import { num, since, type Tone } from './labels'
import { SignIn } from './pages/SignIn'
import { Failed, Kbd, Skeleton, Wordmark, cx, toneFill } from './ui'

const NAV = [
  { group: 'Operate', items: [{ to: '/overview', label: 'Overview', icon: Gauge }, { to: '/queue', label: 'Queue', icon: LayoutList }] },
  { group: 'Understand', items: [{ to: '/intelligence', label: 'Recovery Intelligence', icon: TrendingUp }, { to: '/analytics', label: 'Analytics', icon: ChartColumn }] },
  { group: 'Deploy', items: [{ to: '/lab', label: 'Agent Lab', icon: FlaskConical }, { to: '/playbooks', label: 'Playbooks', icon: SlidersHorizontal }, { to: '/studio', label: 'FDE Studio', icon: TowerControl }] },
]
const ALL = NAV.flatMap((g) => g.items)

/** The state of the two outside systems, from what they last answered. */
export function useHealth(): { key: string; label: string; tone: Tone; text: string }[] {
  const { data } = useSystem()
  if (!data) return []
  const { tms, llm } = data
  const t: [Tone, string] = !tms.connected ? ['warn', 'Key not set'] : !tms.live ? ['warn', 'Local test TMS'] : tms.error ? ['warn', 'Not answering, retrying'] : ['ok', tms.last_full_pass_at ? `Read ${since(tms.last_full_pass_at)}` : 'First read running']
  const m: [Tone, string] = !llm.provider ? ['neutral', 'Off, rules only'] : llm.paused ? ['warn', 'Paused, rules working'] : llm.verified ? ['ok', 'Answering'] : ['neutral', 'Not used yet']
  return [{ key: 'tms', label: 'TMS', tone: t[0], text: t[1] }, { key: 'llm', label: 'Language model', tone: m[0], text: m[1] }]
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
  const nav = useRef<HTMLElement>(null)
  const [find, setFind] = useState(false)
  const health = useHealth()
  const { data } = useOverview('pilot')
  // On a phone the menu is one row that scrolls: keep the current page in it.
  useEffect(() => { const el = nav.current?.querySelector<HTMLElement>('[aria-current=page]'); if (el && nav.current) nav.current.scrollLeft = el.offsetLeft - 60 }, [pathname, !!data?.needs_human])
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement).closest('input, textarea, select, dialog')
      if ((e.key === '/' && !typing && !e.metaKey && !e.ctrlKey) || (e.key.toLowerCase() === 'k' && (e.metaKey || e.ctrlKey))) { e.preventDefault(); setFind(true) }
    }
    addEventListener('keydown', key)
    return () => removeEventListener('keydown', key)
  }, [])
  const page = ALL.find((n) => pathname.startsWith(n.to))?.label ?? (pathname.startsWith('/shipments/') ? pathname.split('/')[2] : 'Rescue Desk')
  useEffect(() => { document.title = `${page} · Rescue Desk` }, [page])
  const signOut = async () => {
    await api('/ops/logout', { method: 'POST' }).catch(() => {})
    queries.clear()
    location.assign('/')
  }
  return (
    <div className="lg:grid lg:min-h-dvh lg:grid-cols-[13.75rem_minmax(0,1fr)]">
      <a href="#main" className="bg-sign text-ink sr-only z-50 rounded px-3 py-2 font-medium focus:not-sr-only focus:fixed focus:top-2 focus:left-2">Skip to content</a>
      <aside className="on-ink bg-ink sticky top-0 z-30 text-white/75 lg:flex lg:h-dvh lg:flex-col print:hidden">
        <div className="flex items-center justify-between px-4 pt-3 lg:pt-4.5 lg:pb-4">
          <Link to="/overview" aria-label="Rescue Desk, overview"><Wordmark light size={26} /></Link>
          <span className="flex items-center gap-1 lg:hidden">
            <button type="button" aria-label="Find" onClick={() => setFind(true)} className="grid size-9 place-items-center"><Search size={17} /></button>
            <button type="button" aria-label="Sign out" onClick={signOut} className="grid size-9 place-items-center"><LogOut size={16} /></button>
          </span>
        </div>
        <button type="button" onClick={() => setFind(true)} className="mx-3 mb-3 flex h-8.5 items-center gap-2 rounded-md border border-white/15 bg-white/6 px-2.5 text-sm text-white/65 transition-colors hover:border-white/30 hover:text-white max-lg:hidden">
          <Search size={14} aria-hidden="true" /> Find or go to <span className="ml-auto"><Kbd light>/</Kbd></span>
        </button>
        <nav ref={nav} aria-label="Main" className="relative flex overflow-x-auto px-2 [scrollbar-width:none] max-lg:pb-1.5 lg:flex-col lg:px-0">
          {NAV.map((g) => (
            <div key={g.group} className="max-lg:contents lg:mb-4">
              <p className="px-5 pb-1.5 text-xs text-white/50 max-lg:hidden">{g.group}</p>
              {g.items.map(({ to, label, icon: Icon }) => {
                const active = pathname.startsWith(to) || (to === '/queue' && pathname.startsWith('/shipments'))
                return (
                  <NavLink
                    key={to} to={to} aria-current={active ? 'page' : undefined}
                    className={cx('relative flex shrink-0 items-center gap-2.5 px-3 py-2 whitespace-nowrap transition-colors lg:h-9 lg:px-5', active ? 'font-medium text-white lg:bg-white/9' : 'hover:text-white lg:hover:bg-white/5')}
                  >
                    {active && <span aria-hidden="true" className="bg-sign absolute max-lg:inset-x-3 max-lg:bottom-0 max-lg:h-[3px] lg:inset-y-0 lg:left-0 lg:w-[3px]" />}
                    <Icon size={16} strokeWidth={1.9} aria-hidden="true" className={cx('max-lg:hidden', active && 'text-sign')} /> {label}
                    {to === '/queue' && !!data?.needs_human && <span className="bg-warn-mark text-ink ml-auto rounded px-1.5 text-xs font-bold max-lg:ml-0" aria-label={`${data.needs_human} need the desk`}>{num(data.needs_human)}</span>}
                  </NavLink>
                )
              })}
            </div>
          ))}
        </nav>
        <div className="mt-auto max-lg:hidden">
          <ul className="space-y-1 px-5 pb-3 text-xs">
            {health.map((h) => <li key={h.key} className="flex items-center gap-2"><span aria-hidden="true" className={cx('size-2 shrink-0 rounded-full', toneFill(h.tone))} /><span className="truncate"><span className="text-white/90">{h.label}</span> {h.text.charAt(0).toLowerCase() + h.text.slice(1)}</span></li>)}
          </ul>
          <a href="/demo" target="_blank" rel="noreferrer" className="flex items-center justify-between border-t border-white/10 px-5 py-2.5 text-sm hover:text-white">Customer demo <ArrowUpRight size={14} /></a>
          <div className="flex items-center justify-between gap-2 border-t border-white/10 px-5 py-3">
            <span className="truncate text-sm font-medium text-white">{name}</span>
            <button type="button" onClick={signOut} className="flex shrink-0 items-center gap-1.5 text-xs hover:text-white">Sign out <LogOut size={13} /></button>
          </div>
        </div>
      </aside>
      <main id="main" key={pathname} className="min-w-0 max-lg:min-h-dvh">
        <Suspense fallback={<Skeleton className="m-6 h-96" />}><Outlet /></Suspense>
      </main>
      {find && <Command onClose={() => setFind(false)} />}
    </div>
  )
}
