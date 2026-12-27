import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowUpRight, ChartColumn, FlaskConical, Gauge, LayoutList, LogOut, OctagonX, PanelLeftClose, PanelLeftOpen, Search, SlidersHorizontal, TowerControl, TrendingUp } from 'lucide-react'
import { Suspense, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router'
import { ApiError, api, useOverview, useSession, useSystem } from './api'
import { Command } from './Command'
import { dateTime, num, since, type Tone } from './labels'
import { SignIn } from './pages/SignIn'
import type { Studio } from './studio'
import { Failed, Kbd, Logo, Skeleton, Wordmark, cx, toneFill } from './ui'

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

const REMEMBER = 'rescue-menu'
const remembered = () => { try { return localStorage.getItem(REMEMBER) === 'small' } catch { return false } }

/** A laptop where the queue and its side panel only fit beside a narrow menu. */
const tight = matchMedia('(min-width: 80rem) and (max-width: 89.99rem)')
const watchTight = (f: () => void) => { tight.addEventListener('change', f); return () => tight.removeEventListener('change', f) }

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
  const [find, setFind] = useState(false)
  const [chosen, setSmall] = useState(remembered)
  // The menu steps aside for the side panel. Opening it by hand wins until the panel is closed.
  const squeezed = useSyncExternalStore(watchTight, () => tight.matches) && pathname === '/queue' && new URLSearchParams(search).has('peek')
  const [anyway, setAnyway] = useState(false)
  if (!squeezed && anyway) setAnyway(false)
  const small = chosen || (squeezed && !anyway)
  const [tip, setTip] = useState<{ text: string; top: number } | null>(null)
  const toggle = () => { setTip(null); if (squeezed && !chosen) return setAnyway((v) => !v); setSmall((v) => { try { localStorage.setItem(REMEMBER, v ? 'wide' : 'small') } catch { /* private window */ } return !v }) }
  const health = useHealth()
  const { data } = useOverview('pilot')
  // The Studio, where the stop is pressed, knows first. Every other page learns it with the counts.
  const studio = useQuery<Studio>({ queryKey: ['studio'], enabled: false }).data?.rollout
  const stopped = pathname === '/studio' && studio ? (studio.paused ? studio : null) : data?.stopped
  // On a phone the menu is one row that scrolls: keep the current page in it.
  useEffect(() => { const el = nav.current?.querySelector<HTMLElement>('[aria-current=page]'); if (el && nav.current) nav.current.scrollLeft = el.offsetLeft - 60 }, [pathname, !!data?.needs_human])
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement).closest('input, textarea, select, dialog')
      if ((e.key === '/' && !typing && !e.metaKey && !e.ctrlKey) || (e.key.toLowerCase() === 'k' && (e.metaKey || e.ctrlKey))) { e.preventDefault(); setFind(true) }
      if (e.key === '[' && !typing && !e.metaKey && !e.ctrlKey && matchMedia('(min-width: 64rem)').matches) toggle()
    }
    addEventListener('keydown', key)
    return () => removeEventListener('keydown', key)
  })
  const page = ALL.find((n) => pathname.startsWith(n.to))?.label ?? (pathname.startsWith('/shipments/') ? pathname.split('/')[2] : 'Rescue Desk')
  useEffect(() => { document.title = `${page} · Rescue Desk` }, [page])
  // With only icons left, the name of the one under the pointer or the focus appears beside it.
  const named = (text: string) => ({
    onMouseEnter: (e: React.MouseEvent) => small && setTip({ text, top: e.currentTarget.getBoundingClientRect().top }),
    onMouseLeave: () => setTip(null),
    onFocus: (e: React.FocusEvent) => small && e.currentTarget.matches(':focus-visible') && setTip({ text, top: e.currentTarget.getBoundingClientRect().top }),
    onBlur: () => setTip(null),
  })
  const label = cx('transition-opacity duration-100', small && 'lg:pointer-events-none lg:opacity-0')
  const signOut = async () => {
    await api('/ops/logout', { method: 'POST' }).catch(() => {})
    queries.clear()
    sessionStorage.clear()  // unsent drafts belong to the person who leaves
    location.assign('/')
  }
  return (
    <div className="menu lg:grid lg:min-h-dvh" data-small={small || undefined}>
      <a href="#main" className="bg-sign text-ink sr-only z-50 rounded px-3 py-2 font-medium focus:not-sr-only focus:fixed focus:top-2 focus:left-2">Skip to content</a>
      <aside className="on-ink bg-ink sticky top-0 z-30 text-white/75 lg:flex lg:h-dvh lg:flex-col lg:overflow-hidden lg:[&>*]:shrink-0 print:hidden">
        <div className="flex items-center justify-between px-4 pt-3 lg:h-16 lg:pt-0">
          <Link to="/overview" aria-label="Rescue Desk, overview" className={cx(small && 'lg:hidden')}><Wordmark light size={26} /></Link>
          {small && <Link to="/overview" aria-label="Rescue Desk, overview" className="max-lg:hidden"><Logo size={24} /></Link>}
          <span className="flex items-center gap-1 lg:hidden">
            <button type="button" aria-label="Find" onClick={() => setFind(true)} className="grid size-9 place-items-center"><Search size={17} /></button>
            <button type="button" aria-label="Sign out" onClick={signOut} className="grid size-9 place-items-center"><LogOut size={16} /></button>
          </span>
        </div>
        <button type="button" aria-label="Find or go to" {...named('Find or go to')} onClick={() => setFind(true)} className="mx-2.5 mb-3 flex h-9 items-center gap-2 overflow-hidden rounded-md border border-white/15 bg-white/6 px-2.5 text-sm whitespace-nowrap text-white/65 transition-colors hover:border-white/30 hover:text-white max-lg:hidden">
          <Search size={14} aria-hidden="true" className="shrink-0" /> <span className={cx('flex flex-1 items-center justify-between', label)}>Find or go to <Kbd light>/</Kbd></span>
        </button>
        <nav ref={nav} aria-label="Main" className="relative flex overflow-x-auto px-2 [scrollbar-width:none] max-lg:pb-1.5 lg:flex-col lg:overflow-x-hidden lg:px-0">
          {NAV.map((g) => (
            <div key={g.group} className="max-lg:contents lg:mb-4">
              <p className={cx('px-5 pb-1.5 text-xs whitespace-nowrap text-white/50 max-lg:hidden', label)}>{g.group}</p>
              {g.items.map(({ to, label: name, icon: Icon }) => {
                const active = pathname.startsWith(to) || (to === '/queue' && pathname.startsWith('/shipments'))
                return (
                  <NavLink
                    key={to} to={to} aria-current={active ? 'page' : undefined} aria-label={to === '/queue' && data?.needs_human ? `${name}, ${data.needs_human} need the desk` : name}
                    {...named(to === '/queue' && data?.needs_human ? `${name}, ${num(data.needs_human)} need the desk` : name)}
                    className={cx('relative flex shrink-0 items-center gap-2.5 px-3 py-2 whitespace-nowrap transition-colors lg:h-9 lg:px-5', active ? 'font-medium text-white lg:bg-white/9' : 'hover:text-white lg:hover:bg-white/5')}
                  >
                    {active && <span aria-hidden="true" className="bg-sign absolute max-lg:inset-x-3 max-lg:bottom-0 max-lg:h-[3px] lg:inset-y-0 lg:left-0 lg:w-[3px]" />}
                    <Icon size={16} strokeWidth={1.9} aria-hidden="true" className={cx('shrink-0 max-lg:hidden', active && 'text-sign')} /> <span className={label}>{name}</span>
                    {to === '/queue' && !!data?.needs_human && <span className={cx('bg-warn-mark text-ink ml-auto rounded px-1.5 text-xs font-bold max-lg:ml-0', small && 'lg:hidden')}>{num(data.needs_human)}</span>}
                    {to === '/queue' && !!data?.needs_human && small && <span aria-hidden="true" className="bg-warn-mark ring-ink absolute top-1.5 left-[1.9rem] size-2 rounded-full ring-2 max-lg:hidden" />}
                  </NavLink>
                )
              })}
            </div>
          ))}
        </nav>
        <div className="mt-auto max-lg:hidden">
          <button
            type="button" aria-expanded={!small} aria-label={small ? 'Open the menu' : 'Collapse the menu'} aria-keyshortcuts="[" {...named('Open the menu')} onClick={toggle}
            className="flex h-10 w-full items-center gap-2.5 px-5 text-sm whitespace-nowrap transition-colors hover:bg-white/5 hover:text-white"
          >
            {small ? <PanelLeftOpen size={16} className="shrink-0" aria-hidden="true" /> : <PanelLeftClose size={16} className="shrink-0" aria-hidden="true" />}
            <span className={cx('flex flex-1 items-center justify-between', label)}>Collapse <Kbd light>[</Kbd></span>
          </button>
          <ul className="space-y-1 border-t border-white/10 px-5 py-3 text-xs whitespace-nowrap">
            {health.map((h) => {
              const text = `${h.label} ${h.text.charAt(0).toLowerCase() + h.text.slice(1)}`
              return <li key={h.key} {...named(text)} className="flex items-center gap-2"><span aria-hidden="true" className={cx('ml-1 size-2 shrink-0 rounded-full', toneFill(h.tone))} /><span className={cx('truncate', label)}>{text}</span></li>
            })}
          </ul>
          <a href="/demo" target="_blank" rel="noreferrer" aria-label="Customer demo, opens in a new tab" {...named('Customer demo')} className="flex h-10 items-center gap-2.5 border-t border-white/10 px-5 text-sm whitespace-nowrap hover:text-white"><ArrowUpRight size={16} className="shrink-0" aria-hidden="true" /><span className={label}>Customer demo</span></a>
          <div className="flex h-11 items-center gap-2.5 border-t border-white/10 px-5 text-sm whitespace-nowrap">
            <button type="button" onClick={signOut} aria-label="Sign out" {...named(`Sign out ${name}`)} className="shrink-0 hover:text-white"><LogOut size={16} /></button>
            <span className={cx('flex min-w-0 flex-1 items-center justify-between gap-2', label)}><span className="truncate font-medium text-white">{name}</span><button type="button" tabIndex={-1} aria-hidden="true" onClick={signOut} className="text-xs hover:text-white">Sign out</button></span>
          </div>
        </div>
      </aside>
      <main id="main" key={pathname} style={{ '--bar': stopped ? '2.3125rem' : '0px' } as React.CSSProperties} className="min-w-0 max-lg:min-h-dvh">
        {stopped && (
          <div role="alert" className="on-ink bg-bad flex flex-wrap items-center gap-x-2 gap-y-0.5 px-4 py-2 text-white sm:px-6 print:hidden">
            <OctagonX size={16} className="shrink-0" aria-hidden="true" /><span className="font-semibold">Agent stopped</span>
            <span className="min-w-0 flex-1 max-sm:order-last max-sm:basis-full">{stopped.by && `by ${stopped.by}`}{stopped.at && `, ${dateTime(stopped.at)}`}. No messages and no TMS changes on pilot shipments.</span>
            {pathname !== '/studio' && <Link to="/studio" className="font-medium underline max-sm:ml-auto">Open FDE Studio</Link>}
          </div>
        )}
        <Suspense fallback={<Skeleton className="m-6 h-96" />}><Outlet /></Suspense>
      </main>
      {tip && <span aria-hidden="true" style={{ top: tip.top }} className="bg-ink pointer-events-none fixed left-16 z-40 rounded-md px-2.5 py-1.5 text-sm whitespace-nowrap text-white shadow-(--shadow-pop) max-lg:hidden">{tip.text}</span>}
      {find && <Command onClose={() => setFind(false)} />}
    </div>
  )
}
