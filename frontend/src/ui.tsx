import { AlertCircle, Check, ChevronRight, Info, X } from 'lucide-react'
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from 'react'
import type { Tone } from './labels'

export const cx = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(' ')

/** A doorway that is also a D, with the parcel's arrow going in. */
export function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" className="shrink-0">
      <rect width="32" height="32" rx="7" fill="var(--color-sign)" />
      <g fill="none" stroke="var(--color-ink)" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round">
        <path d="M12 11V7.500h3.500a8.500 8.500 0 0 1 0 17H12V21" />
        <path d="M5.500 16h11.500M13.200 12.200 17 16l-3.800 3.800" />
      </g>
    </svg>
  )
}

export const Wordmark = ({ light, size = 28 }: { light?: boolean; size?: number }) => (
  <span className="flex items-center gap-2.5">
    <Logo size={size} />
    <span className={cx('sign text-lg leading-none whitespace-nowrap', light ? 'text-white' : 'text-ink')}>Dellivery <span className={light ? 'text-white/65' : 'text-muted'}>Rescue Desk</span></span>
  </span>
)

type Variant = 'primary' | 'sign' | 'secondary' | 'ghost' | 'danger' | 'stop'
const VARIANT: Record<Variant, string> = {
  primary: 'bg-ink text-white hover:bg-ink-2 border-ink',
  sign: 'bg-sign text-ink hover:bg-sign-2 border-sign hover:border-sign-2 font-semibold',
  secondary: 'bg-card text-ink border-line-2 hover:border-ink-3',
  ghost: 'border-transparent text-muted hover:text-ink hover:bg-canvas-2',
  danger: 'bg-card text-bad border-bad/40 hover:bg-bad-soft',
  stop: 'bg-bad text-white border-bad hover:bg-[#961824]',
}
export const buttonClass = (variant: Variant = 'secondary', small?: boolean) =>
  cx('inline-flex items-center justify-center gap-1.5 rounded-md border font-medium whitespace-nowrap transition-colors disabled:opacity-45', small ? 'h-8 px-2.5 text-sm' : 'h-9 px-3.5 text-base', VARIANT[variant])

export function Button({ variant, small, busy, className, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; small?: boolean; busy?: boolean }) {
  return <button type="button" {...rest} disabled={rest.disabled || busy} aria-busy={busy} className={cx(buttonClass(variant, small), className)}>{children}</button>
}

const DOT: Record<Tone, string> = { neutral: 'bg-line-2', info: 'bg-info-mark', ok: 'bg-ok-mark', warn: 'bg-warn-mark', bad: 'bg-bad-mark' }
const TEXT: Record<Tone, string> = { neutral: 'text-body', info: 'text-info', ok: 'text-ok', warn: 'text-warn', bad: 'text-bad' }
const TONE: Record<Tone, string> = { neutral: 'bg-canvas-2 text-body', info: 'bg-info-soft text-info', ok: 'bg-ok-soft text-ok', warn: 'bg-warn-soft text-warn', bad: 'bg-bad-soft text-bad' }
export const toneText = (t: Tone) => TEXT[t]
export const toneFill = (t: Tone) => DOT[t]

/** Quiet state, for tables: a dot and a word. */
export const Status = ({ tone = 'neutral', children }: { tone?: Tone; children: ReactNode }) => (
  <span className={cx('inline-flex min-w-0 items-center gap-1.5 whitespace-nowrap', TEXT[tone])}><span aria-hidden="true" className={cx('size-2 shrink-0 rounded-full', DOT[tone])} /><span className="truncate">{children}</span></span>
)
/** Loud state, for headers. */
export const Tag = ({ tone = 'neutral', children }: { tone?: Tone; children: ReactNode }) => (
  <span className={cx('inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs font-semibold whitespace-nowrap', TONE[tone])}>{children}</span>
)
export const Kbd = ({ children, light }: { children: ReactNode; light?: boolean }) => (
  <kbd aria-hidden="true" className={cx('rounded border px-1 font-sans text-xs leading-4', light ? 'border-white/20 text-white/60' : 'border-line-2 text-faint')}>{children}</kbd>
)

/** The bar on top of every desk page. */
export const PageHead = ({ title, children, sub }: { title: string; sub?: ReactNode; children?: ReactNode }) => (
  <header className="bg-card border-line flex min-h-14 flex-wrap items-center justify-between gap-x-6 gap-y-2 border-b px-4 py-2.5 sm:px-6">
    <div className="flex min-w-0 flex-wrap items-baseline gap-x-3">
      <h1 className="sign text-xl">{title}</h1>
      {sub && <span className="text-muted text-sm">{sub}</span>}
    </div>
    <div className="flex flex-wrap items-center gap-2 print:hidden">{children}</div>
  </header>
)

/** Heading for a block on the page. */
export const Title = ({ children, note, action, id }: { children: ReactNode; note?: ReactNode; action?: ReactNode; id?: string }) => (
  <div className="mb-3 flex min-h-8 flex-wrap items-center justify-between gap-x-3 gap-y-2">
    <div className="flex max-w-full flex-wrap items-baseline gap-x-2.5"><h2 id={id} className="sign text-lg">{children}</h2>{note && <span className="text-muted text-sm">{note}</span>}</div>
    {action}
  </div>
)

/** A white panel on the canvas, for a chart or a list. Tables and workspaces go edge to edge instead. */
export const Panel = ({ title, note, action, children, className }: { title?: ReactNode; note?: ReactNode; action?: ReactNode; children: ReactNode; className?: string }) => (
  <section className={cx('bg-card border-line min-w-0 rounded-lg border p-4 sm:p-5', className)}>
    {title && <Title note={note} action={action}>{title}</Title>}
    {children}
  </section>
)

/** Detail that is only read when it is needed. */
export const More = ({ label, children, className, open }: { label: ReactNode; children: ReactNode; className?: string; open?: boolean }) => (
  <details open={open} className={cx('group/more', className)}>
    <summary className="text-ink inline-flex max-w-full items-center gap-1 text-sm font-medium hover:underline"><ChevronRight size={14} className="text-muted transition-transform group-open/more:rotate-90" aria-hidden="true" />{label}</summary>
    <div className="pt-2.5">{children}</div>
  </details>
)
/** A short explanation behind an icon. Reachable by keyboard. */
export const Hint = ({ children, label = 'What this means', left, up }: { children: ReactNode; label?: string; left?: boolean; up?: boolean }) => (
  <span className="group/hint relative inline-flex align-middle">
    <button type="button" aria-label={label} className="text-faint hover:text-ink rounded-full"><Info size={14} /></button>
    <span role="tooltip" className={cx('bg-ink pointer-events-none absolute z-40 hidden w-60 rounded-md px-3 py-2 text-left font-sans text-sm font-normal text-white shadow-(--shadow-pop) group-focus-within/hint:block group-hover/hint:block', up ? 'bottom-full mb-1.5' : 'top-full mt-1.5', left ? 'right-0' : '-left-2')}>{children}</span>
  </span>
)

export const Skeleton = ({ className }: { className: string }) => <div className={cx('skeleton', className)} />

export const Empty = ({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) => (
  <div className="flex flex-col items-center px-6 py-14 text-center">
    <p className="sign text-ink text-lg">{title}</p>
    {children && <p className="text-muted mt-1 max-w-sm">{children}</p>}
    {action && <div className="mt-4">{action}</div>}
  </div>
)

export const Failed = ({ error, retry }: { error: Error; retry: () => void }) => (
  <div role="alert" className="border-bad/30 bg-bad-soft flex flex-wrap items-center justify-between gap-3 rounded-lg border px-4 py-3">
    <span className="text-bad flex items-center gap-2"><AlertCircle size={16} /> {error.message}</span>
    <Button onClick={retry}>Try again</Button>
  </div>
)

export function Tabs<T extends string>({ value, onChange, items, label, light }: { value: T; onChange: (v: T) => void; items: { key: T; label: string; count?: number; hot?: boolean; apart?: boolean }[]; label: string; light?: boolean }) {
  const refs = useRef<(HTMLButtonElement | null)[]>([])
  const at = items.findIndex((i) => i.key === value)
  // A narrow row scrolls: keep the chosen tab in it, also when counts arrive or a side panel opens.
  useEffect(() => {
    const el = refs.current[at]
    const row = el?.parentElement
    if (!el || !row) return
    const show = () => { row.scrollLeft = el.offsetLeft - (row.clientWidth - el.offsetWidth) / 2 }
    const watch = new ResizeObserver(show)
    for (const x of [row, ...row.children]) watch.observe(x)
    return () => watch.disconnect()
  }, [at, items.length])
  const move = (e: React.KeyboardEvent, i: number) => {
    const step = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0
    if (!step) return
    const next = (i + step + items.length) % items.length
    refs.current[next]?.focus()
    onChange(items[next].key)
  }
  return (
    <div role="tablist" aria-label={label} className={cx('relative flex min-w-0 overflow-x-auto [scrollbar-width:none]', items.length === 5 ? 'gap-5 xl:gap-3.5' : items.length > 6 ? 'gap-4' : 'gap-5')}>
      {items.map((it, i) => (
        <button
          key={it.key} ref={(el) => void (refs.current[i] = el)} role="tab" type="button" aria-selected={value === it.key} tabIndex={value === it.key ? 0 : -1}
          onKeyDown={(e) => move(e, i)} onClick={() => onChange(it.key)}
          className={cx('flex h-10 shrink-0 items-center gap-1.5 border-b-[3px] pt-[3px] whitespace-nowrap -outline-offset-2 transition-colors', it.apart && 'relative ml-2 before:absolute before:top-3 before:-left-3 before:h-4 before:border-l before:border-line-2', value === it.key ? 'text-ink border-sign font-semibold' : cx('hover:text-ink border-transparent', light ? 'text-body' : 'text-muted'))}
        >
          {it.label}
          {it.count !== undefined && <span className={cx('rounded px-1 text-xs', it.hot && it.count > 0 ? 'bg-warn-soft text-warn font-semibold' : 'text-muted font-normal')}>{it.count.toLocaleString('en-IN')}</span>}
        </button>
      ))}
    </div>
  )
}

/** A choice between a few views of the same thing. */
export function Segmented<T extends string>({ value, onChange, items, label }: { value: T; onChange: (v: T) => void; items: { key: T; label: string }[]; label: string }) {
  return (
    <div role="group" aria-label={label} className="bg-canvas-2 inline-flex rounded-md p-0.5">
      {items.map((it) => <button key={it.key} type="button" aria-pressed={value === it.key} onClick={() => onChange(it.key)} className={cx('h-7 rounded-[5px] px-2.5 text-sm whitespace-nowrap transition-colors', value === it.key ? 'bg-card text-ink font-medium shadow-sm' : 'text-muted hover:text-ink')}>{it.label}</button>)}
    </div>
  )
}

/** A focused action in the middle, or with `side` a panel from the right for reading detail. */
export function Dialog({ title, sub, onClose, children, side, wide }: { title: string; sub?: ReactNode; onClose: () => void; children: ReactNode; side?: boolean; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => ref.current?.showModal(), [])
  return (
    <dialog
      ref={ref} onClose={onClose} onClick={(e) => e.target === ref.current && ref.current?.close()} aria-label={title}
      className={cx('bg-card text-body p-0 shadow-(--shadow-pop) backdrop:bg-ink/45', side ? cx('slide mt-0 mr-0 mb-0 ml-auto h-dvh max-h-none max-w-full', wide ? 'w-[min(46rem,100vw)]' : 'w-[min(34rem,100vw)]') : 'rise m-auto w-[min(28rem,calc(100vw-2rem))] rounded-xl')}
    >
      <div className={cx(side && 'flex h-full flex-col')}>
        <div className="border-line flex items-start justify-between gap-3 border-b px-5 py-3.5">
          <div className="min-w-0"><h2 className="sign text-lg">{title}</h2>{sub && <p className="text-muted text-sm">{sub}</p>}</div>
          <Button variant="ghost" small aria-label="Close" className="-mr-2 px-2" onClick={() => ref.current?.close()}><X size={17} /></Button>
        </div>
        <div className={cx('p-5', side && 'min-h-0 flex-1 overflow-y-auto')} tabIndex={side ? 0 : undefined}>{children}</div>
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
            <div key={t.id} className="rise bg-ink pointer-events-auto flex max-w-sm items-start gap-2.5 rounded-md px-3.5 py-2.5 text-white shadow-(--shadow-pop)">
              <Icon size={16} className={cx('mt-0.5 shrink-0', t.tone === 'ok' ? 'text-sign' : t.tone === 'error' ? 'text-[#ff9d92]' : 'text-white/70')} />
              <span>{t.text}</span>
            </div>
          )
        })}
      </div>
    </ToastContext>
  )
}

/** The demo-data label. One wording everywhere. */
export const Synthetic = ({ n }: { n: number }) => n > 0 && (
  <span className="text-ink inline-flex items-center gap-1.5 rounded border border-dashed border-ink-3 px-1.5 py-0.5 text-xs font-medium">
    {n.toLocaleString('en-IN')} with demo replies <Hint left label="About the demo data">On these shipments a script plays the customer. The agent and its TMS calls are real sandbox calls. Reply and speed figures are not a forecast.</Hint>
  </span>
)
