import { useQuery, useQueryClient } from '@tanstack/react-query'
import { BarChart3, LayoutDashboard, ListFilter, MessagesSquare, Pencil, SlidersHorizontal } from 'lucide-react'
import { Suspense, useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router'
import { ApiError, api, operator, passcode, useOverview, useSystem } from './api'
import { ago } from './labels'
import { Button, Dialog, Logo, Skeleton, cx } from './ui'

const NAV = [
  { to: '/', label: 'Overview', icon: LayoutDashboard },
  { to: '/queue', label: 'Queue', icon: ListFilter },
  { to: '/analytics', label: 'Analytics', icon: BarChart3 },
  { to: '/brands', label: 'Brand rules', icon: SlidersHorizontal },
  { to: '/try', label: 'Try as customer', icon: MessagesSquare },
]

function Gate({ onDone }: { onDone: () => void }) {
  const [value, setValue] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    passcode.set(value)
    try {
      await api('/ops/session')
      onDone()
    } catch (err) {
      setError(err instanceof ApiError && err.status === 401 ? 'That passcode is not right.' : (err as Error).message)
    }
    setBusy(false)
  }
  return (
    <main className="grid min-h-dvh place-items-center p-4">
      <form onSubmit={submit} className="border-line bg-card w-full max-w-xs rounded-lg border p-6">
        <Logo size={36} />
        <h1 className="text-ink mt-4 text-lg font-semibold">Dellivery Rescue Desk</h1>
        <label className="mt-4 block">
          <span className="text-ink mb-1 block font-medium">Desk passcode</span>
          <input className="field" type="password" autoFocus value={value} onChange={(e) => setValue(e.target.value)} />
        </label>
        {error && <p role="alert" className="text-red mt-2">{error}</p>}
        <Button type="submit" variant="primary" busy={busy} className="mt-4 w-full">Open the desk</Button>
      </form>
    </main>
  )
}

function Health() {
  const { data } = useSystem()
  if (!data) return null
  const { tms } = data
  const [dot, text] = !tms.connected
    ? ['bg-amber-mark', 'TMS key not set']
    : !tms.live
      ? ['bg-amber-mark', 'Local test TMS, not live']
    : tms.error
      ? ['bg-amber-mark', 'TMS not answering, retrying']
      : ['bg-teal-bright', tms.last_full_pass_at ? `TMS synced ${ago(tms.last_full_pass_at)} ago`.replace('just now ago', 'just now') : 'Reading NDRs from TMS']
  return (
    <p className="flex items-center gap-2 text-xs text-white/70">
      <span className={cx('size-1.5 rounded-full', dot)} /> {text}
    </p>
  )
}

export function Layout() {
  const queries = useQueryClient()
  const { pathname } = useLocation()
  const session = useQuery({ queryKey: ['session'], queryFn: () => api('/ops/session'), retry: false, staleTime: Infinity })
  const locked = session.error instanceof ApiError && session.error.status === 401
  const { data } = useOverview('pilot')
  const [name, setName] = useState(operator.get())
  const [editing, setEditing] = useState(false)

  if (locked) return <Gate onDone={() => queries.invalidateQueries()} />

  return (
    <div className="lg:grid lg:min-h-dvh lg:grid-cols-[13.5rem_minmax(0,1fr)]">
      <a href="#main" className="bg-ink sr-only z-50 rounded px-3 py-2 text-white focus:not-sr-only focus:fixed focus:top-2 focus:left-2">Skip to content</a>
      <aside className="bg-ink sticky top-0 z-30 text-white lg:flex lg:h-dvh lg:flex-col">
        <div className="flex items-center justify-between px-4 pt-3 lg:pt-5 lg:pb-5">
          <NavLink to="/" className="flex items-center gap-2.5">
            <Logo />
            <span className="leading-tight">
              <span className="block text-[0.9375rem] font-semibold">Rescue Desk</span>
              <span className="block text-2xs text-white/60">Dellivery NDR</span>
            </span>
          </NavLink>
          <button className="flex items-center gap-1.5 text-xs text-white/70 lg:hidden" onClick={() => setEditing(true)}>{name} <Pencil size={11} /></button>
        </div>
        <nav aria-label="Main" className="flex gap-1 overflow-x-auto px-2 py-2 lg:flex-col lg:py-0">
          {NAV.map(({ to, label, icon: Icon }) => {
            const active = to === '/' ? pathname === '/' : pathname.startsWith(to) || (to === '/queue' && pathname.startsWith('/shipments'))
            return (
              <NavLink
                key={to}
                to={to}
                aria-current={active ? 'page' : undefined}
                className={cx('flex shrink-0 items-center gap-2.5 rounded-md px-2.5 py-2 whitespace-nowrap transition-colors', active ? 'bg-white/12 font-medium text-white' : 'text-white/70 hover:bg-white/6 hover:text-white')}
              >
                <Icon size={16} strokeWidth={1.9} /> {label}
                {to === '/queue' && !!data?.needs_human && (
                  <span title="Conversations that need the desk" className="ml-auto rounded bg-amber-soft px-1.5 text-xs font-semibold text-amber">{data.needs_human.toLocaleString('en-IN')}</span>
                )}
              </NavLink>
            )
          })}
        </nav>
        <div className="mt-auto hidden border-t border-white/10 px-4 py-4 lg:block">
          <button onClick={() => setEditing(true)} className="mb-2 flex items-center gap-1.5 font-medium text-white" aria-label={`Working as ${name}. Change name`}>
            {name} <Pencil size={12} className="text-white/50" />
          </button>
          <Health />
        </div>
      </aside>

      <main id="main" key={pathname} className="rise mx-auto w-full max-w-[90rem] min-w-0 px-4 py-5 sm:px-6 lg:px-8 lg:py-7">
        <Suspense fallback={<Skeleton className="h-96" />}>
          <Outlet />
        </Suspense>
      </main>

      {editing && (
        <Dialog title="Your name on the desk" onClose={() => setEditing(false)}>
          <form
            method="dialog"
            onSubmit={(e) => {
              const value = String(new FormData(e.currentTarget).get('name')).trim() || 'Desk 1'
              operator.set(value)
              setName(value)
            }}
          >
            <p className="text-muted mb-3">Shown to colleagues and recorded in each shipment's timeline when you take over.</p>
            <input name="name" className="field" defaultValue={name} maxLength={40} aria-label="Name" autoFocus />
            <Button type="submit" variant="primary" className="mt-4 w-full">Save name</Button>
          </form>
        </Dialog>
      )}
    </div>
  )
}
