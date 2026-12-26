import { AlertCircle, Check, Info, X } from 'lucide-react'
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from 'react'
import type { Tone } from './labels'

export const cx = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(' ')

/** A route that turns back and becomes a D: the hollow stop is the failed attempt, the solid one the rescue. */
export function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" className="shrink-0">
      <rect width="32" height="32" rx="7" fill="var(--color-ink)" />
      <path d="M10 23.5h6a7.5 7.5 0 0 0 0-15h-6" fill="none" stroke="#fff" strokeWidth="3" strokeLinecap="round" />
      <circle cx="10" cy="23.5" r="3.2" fill="var(--color-ink)" stroke="#fff" strokeWidth="2" />
      <circle cx="10" cy="8.5" r="4" fill="var(--color-teal-bright)" />
    </svg>
  )
}

export const Wordmark = ({ light }: { light?: boolean }) => (
  <span className="flex items-center gap-2.5">
    <Logo />
    <span className="leading-tight">
      <span className={cx('block text-[0.9375rem] font-semibold tracking-[-0.01em]', light ? 'text-white' : 'text-ink')}>Rescue Desk</span>
      <span className={cx('block text-2xs', light ? 'text-white/70' : 'text-muted')}>by Dellivery</span>
    </span>
  </span>
)

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger'
const VARIANT: Record<Variant, string> = {
  primary: 'bg-ink text-white hover:bg-ink-2 border-ink',
  secondary: 'bg-card text-ink border-line-2 hover:border-ink-3 hover:bg-paper',
  ghost: 'border-transparent text-muted hover:text-ink hover:bg-paper-2',
  danger: 'bg-card text-red border-red/40 hover:bg-red-soft',
}

export function Button({ variant = 'secondary', busy, className, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean }) {
  return (
    <button
      type="button"
      {...rest}
      disabled={rest.disabled || busy}
      aria-busy={busy}
      className={cx(
        'inline-flex h-9 items-center justify-center gap-1.5 rounded-md border px-3 text-sm font-medium whitespace-nowrap transition-colors disabled:opacity-50',
        VARIANT[variant],
        className,
      )}
    >
      {children}
    </button>
  )
}

const TONE: Record<Tone, string> = {
  neutral: 'bg-paper-2 text-body',
  ink: 'bg-[#e3e8f1] text-ink-2',
  teal: 'bg-teal-soft text-teal-2',
  amber: 'bg-amber-soft text-amber',
  red: 'bg-red-soft text-red',
}
export const Tag = ({ tone = 'neutral', children }: { tone?: Tone; children: ReactNode }) => (
  <span className={cx('inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium whitespace-nowrap', TONE[tone])}>{children}</span>
)

/** A titled block on the work surface. Blocks are separated by rules, not boxes. */
export function Section({ title, note, action, children, className }: { title: string; note?: ReactNode; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cx('min-w-0', className)}>
      <header className="mb-2.5 flex items-start justify-between gap-3">
        <div>
          <h2 className="text-ink text-[0.9375rem] font-semibold">{title}</h2>
          {note && <p className="text-muted mt-0.5 max-w-2xl text-[0.8125rem]">{note}</p>}
        </div>
        {action}
      </header>
      {children}
    </section>
  )
}

/** The bar on top of every desk page. */
export const PageHead = ({ title, children, sub }: { title: string; sub?: ReactNode; children?: ReactNode }) => (
  <div className="border-line bg-card flex min-h-14 flex-wrap items-center justify-between gap-x-6 gap-y-2 border-b px-4 py-2.5 sm:px-6">
    <div className="flex min-w-0 flex-wrap items-baseline gap-x-3">
      <h1 className="text-ink text-base font-semibold">{title}</h1>
      {sub && <p className="text-muted text-[0.8125rem]">{sub}</p>}
    </div>
    <div className="flex flex-wrap items-center gap-2">{children}</div>
  </div>
)

export const Skeleton = ({ className }: { className: string }) => <div className={cx('skeleton', className)} />

export const Empty = ({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) => (
  <div className="flex flex-col items-center px-6 py-14 text-center">
    <p className="text-ink font-medium">{title}</p>
    {children && <p className="text-muted mt-1 max-w-sm">{children}</p>}
    {action && <div className="mt-4">{action}</div>}
  </div>
)

export const Failed = ({ error, retry }: { error: Error; retry: () => void }) => (
  <div role="alert" className="border-red/30 bg-red-soft flex flex-wrap items-center justify-between gap-3 rounded-lg border px-4 py-3">
    <span className="text-red flex items-center gap-2">
      <AlertCircle size={16} /> {error.message}
    </span>
    <Button onClick={retry}>Try again</Button>
  </div>
)

export function Tabs<T extends string>({ value, onChange, items, label }: { value: T; onChange: (v: T) => void; items: { key: T; label: string; count?: number }[]; label: string }) {
  const refs = useRef<(HTMLButtonElement | null)[]>([])
  const move = (e: React.KeyboardEvent, i: number) => {
    const step = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0
    if (!step) return
    const next = (i + step + items.length) % items.length
    refs.current[next]?.focus()
    onChange(items[next].key)
  }
  return (
    <div role="tablist" aria-label={label} className="flex overflow-x-auto">
      {items.map((it, i) => (
        <button
          key={it.key}
          ref={(el) => void (refs.current[i] = el)}
          role="tab"
          type="button"
          aria-selected={value === it.key}
          tabIndex={value === it.key ? 0 : -1}
          onKeyDown={(e) => move(e, i)}
          onClick={() => onChange(it.key)}
          className={cx(
            'flex h-9 shrink-0 items-center gap-1.5 border-b-2 px-[0.5625rem] text-sm whitespace-nowrap -outline-offset-2',
            value === it.key ? 'border-ink text-ink font-medium' : 'text-muted hover:text-ink border-transparent',
          )}
        >
          {it.label}
          {it.count !== undefined && <span className={value === it.key ? 'text-ink-3' : 'text-faint'}>{it.count.toLocaleString('en-IN')}</span>}
        </button>
      ))}
    </div>
  )
}

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => ref.current?.showModal(), [])
  return (
    <dialog
      ref={ref}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && ref.current?.close()}
      aria-label={title}
      className="border-line bg-card text-body m-auto w-[min(28rem,calc(100vw-2rem))] rounded-lg border p-0 shadow-xl backdrop:bg-ink/40"
    >
      <div className="p-5">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-ink text-base font-semibold">{title}</h2>
          <Button variant="ghost" aria-label="Close" className="-mr-2 px-2" onClick={() => ref.current?.close()}>
            <X size={16} />
          </Button>
        </div>
        {children}
      </div>
    </dialog>
  )
}

type Toast = { id: number; tone: 'ok' | 'error' | 'info'; text: string }
const ToastContext = createContext<(text: string, tone?: Toast['tone']) => void>(() => {})
export const useToast = () => useContext(ToastContext)

export function ToastHost({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const next = useRef(1)
  const push = useCallback((text: string, tone: Toast['tone'] = 'ok') => {
    const id = next.current++
    setToasts((t) => [...t.slice(-2), { id, tone, text }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), tone === 'error' ? 8000 : 4500)
  }, [])
  const ICON = { ok: Check, error: AlertCircle, info: Info }
  return (
    <ToastContext value={push}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed inset-x-4 bottom-4 z-50 flex flex-col items-center gap-2 sm:left-auto sm:items-end">
        {toasts.map((t) => {
          const Icon = ICON[t.tone]
          return (
            <div key={t.id} className="rise bg-ink pointer-events-auto flex max-w-sm items-start gap-2.5 rounded-md px-3.5 py-2.5 text-white shadow-lg">
              <Icon size={16} className={cx('mt-0.5 shrink-0', t.tone === 'ok' && 'text-teal-bright', t.tone === 'error' && 'text-[#ff9d92]')} />
              <span>{t.text}</span>
            </div>
          )
        })}
      </div>
    </ToastContext>
  )
}

/** A thin horizontal bar with its value beside it. The label always carries the meaning, never colour alone. */
export function Bar({ value, max, tone = 'ink' }: { value: number; max: number; tone?: Tone }) {
  const fill = { neutral: 'bg-line-2', ink: 'bg-ink-3', teal: 'bg-teal', amber: 'bg-amber-mark', red: 'bg-red' }[tone]
  return (
    <div className="bg-paper h-2 w-full overflow-hidden rounded-r-[4px]" aria-hidden="true">
      <div className={cx('h-full rounded-r-[4px]', fill)} style={{ width: `${max ? Math.max(value ? 1 : 0, (100 * value) / max) : 0}%` }} />
    </div>
  )
}
