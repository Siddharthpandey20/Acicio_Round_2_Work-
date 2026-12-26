import { useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { REASON, day, num, type Tone } from './labels'
import { cx, toneFill } from './ui'

const FILL: Record<Tone | 'ink' | 'soft', string> = { neutral: 'bg-line-2', info: 'bg-info-mark', ok: 'bg-ok-mark', warn: 'bg-warn-mark', bad: 'bg-bad-mark', ink: 'bg-ink-3', soft: 'bg-line' }
export type Fill = keyof typeof FILL

/** A thin bar. The number beside it always carries the value. */
export const Bar = ({ value, max, tone = 'ink' }: { value: number; max: number; tone?: Fill }) => (
  <span className="bg-canvas-2 block h-2 w-full overflow-hidden rounded-r-[4px]" aria-hidden="true">
    <span className={cx('block h-full rounded-r-[4px]', FILL[tone])} style={{ width: `${max ? Math.max(value ? 1 : 0, (100 * value) / max) : 0}%` }} />
  </span>
)

/** A value over a mark. Wrap any mark in it. */
export const Tip = ({ text, children, className }: { text: ReactNode; children: ReactNode; className?: string }) => (
  <span className={cx('group/tip relative', className)}>
    {children}
    <span role="presentation" className="bg-ink pointer-events-none absolute bottom-full left-1/2 z-30 mb-1.5 hidden -translate-x-1/2 rounded px-2 py-1 text-xs whitespace-nowrap text-white shadow-(--shadow-pop) group-focus-within/tip:block group-hover/tip:block">{text}</span>
  </span>
)

/** Ranked bars with a label and a number. Each row can open the matching list. */
export function Ranked({ rows, max, unit }: { rows: { key: string; label: ReactNode; value: number; note?: string; to?: string; tone?: Fill }[]; max?: number; unit?: string }) {
  const top = max ?? Math.max(1, ...rows.map((r) => r.value))
  return (
    <ul className="space-y-0.5">
      {rows.map((r) => {
        const body = (
          <>
            <span className="flex items-baseline justify-between gap-3"><span className="text-ink truncate group-hover:underline">{r.label}</span><span className="text-ink shrink-0 font-medium">{num(r.value)}{unit}{r.note && <span className="text-muted ml-1.5 inline-block min-w-9 text-right text-sm font-normal">{r.note}</span>}</span></span>
            <span className="mt-1.5 block"><Bar value={r.value} max={top} tone={r.tone} /></span>
          </>
        )
        return <li key={r.key}>{r.to ? <Link to={r.to} className="group hover:bg-canvas -mx-2 block rounded px-2 py-1.5">{body}</Link> : <div className="py-1.5">{body}</div>}</li>
      })}
    </ul>
  )
}

/** One whole, split into parts. The legend carries names and numbers. */
export function Split({ parts, label }: { parts: { key: string; label: string; value: number; tone: Fill; to?: string }[]; label: string; }) {
  const total = parts.reduce((n, p) => n + p.value, 0)
  const shown = parts.filter((p) => p.value > 0)
  return (
    <figure aria-label={label}>
      <div className="flex h-7 gap-[2px]">
        {shown.map((p, i) => <span key={p.key} className="grid min-w-1.5" style={{ flex: `${p.value} 1 0` }}><Tip text={`${p.label}: ${num(p.value)}`}><span className={cx('block h-full w-full', i === 0 && 'rounded-l-[4px]', i === shown.length - 1 && 'rounded-r-[4px]', FILL[p.tone])} /></Tip></span>)}
      </div>
      <figcaption className="mt-4 grid grid-cols-[minmax(0,1fr)] gap-x-8 sm:grid-cols-2">
        {parts.map((p) => {
          const row = <><span aria-hidden="true" className={cx('size-2.5 shrink-0 rounded-[3px]', FILL[p.tone])} /><span className="text-ink min-w-0 flex-1 truncate group-hover:underline">{p.label}</span><span className="text-ink font-medium">{num(p.value)}</span><span className="text-muted w-12 text-right text-sm">{total ? `${((100 * p.value) / total).toFixed(1)}%` : ''}</span></>
          const cls = 'flex items-center gap-2 border-b border-line py-1.5'
          return p.to ? <Link key={p.key} to={p.to} className={cx('group hover:bg-canvas', cls)}>{row}</Link> : <span key={p.key} className={cls}>{row}</span>
        })}
      </figcaption>
    </figure>
  )
}

/** Failed deliveries per day, with the day's reasons as a heat table under each column. */
export function Days({ days }: { days: { date: string; total: number; reasons: Record<string, number> }[] }) {
  const [on, setOn] = useState<number | null>(null)
  const max = Math.max(1, ...days.map((d) => d.total))
  const reasons = Object.keys(REASON)
  const hot = Math.max(1, ...days.flatMap((d) => Object.values(d.reasons)))
  const short = (d: string) => day(d).split(', ')
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Failed deliveries by day and reason">
      <table className="w-full min-w-[20rem] table-fixed border-separate border-spacing-x-[2px] border-spacing-y-[2px]" onMouseLeave={() => setOn(null)}>
        <colgroup><col className="w-22 sm:w-32" />{days.map((d) => <col key={d.date} />)}</colgroup>
        <thead>
          <tr className="align-bottom">
            <th scope="col" className="text-muted text-left text-xs font-normal">All reasons</th>
            {days.map((d, i) => (
              <th key={d.date} scope="col" onMouseEnter={() => setOn(i)} className="font-normal">
                <span className="text-ink block text-sm font-medium">{num(d.total)}</span>
                <span className="mt-1 flex h-28 items-end justify-center"><span className={cx('w-full max-w-14 rounded-t-[4px] transition-colors', on === i ? 'bg-sign' : 'bg-ink-3')} style={{ height: `${Math.max(2, (100 * d.total) / max)}%` }} /></span>
                <span className={cx('block border-t border-line-2 pt-1 text-xs', on === i ? 'text-ink font-medium' : 'text-muted')}>{short(d.date)[1] ?? short(d.date)[0]}</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {reasons.map((k) => (
            <tr key={k}>
              <th scope="row" className="text-body truncate pr-2 text-left text-sm font-normal">{REASON[k]}</th>
              {days.map((d, i) => { const n = d.reasons[k] ?? 0; const s = n / hot; return <td key={d.date} onMouseEnter={() => setOn(i)} className={"text-ink h-7 rounded-[3px] text-center text-xs"} style={{ background: n ? `color-mix(in oklab, var(--color-ink-3) ${Math.round(6 + s * 56)}%, var(--color-canvas))` : 'var(--color-canvas)' }}>{n || ''}</td> })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** A measured value against a limit or a target, on one line. */
export function Against({ label, value, shown, target, targetLabel, note, max, better = 'lower' }: { label: string; value: number | null; shown: string; target?: number; targetLabel?: string; note?: ReactNode; max?: number; better?: 'lower' | 'higher' }) {
  const top = max ?? Math.max(value ?? 0, target ?? 0) * 1.15
  const good = value !== null && target !== undefined && (better === 'lower' ? value <= target : value >= target)
  const x = (n: number) => `${top ? Math.min(100, (100 * n) / top) : 0}%`
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3"><span className="text-body">{label}</span><span className="sign text-ink text-lg">{shown}</span></div>
      <div className="relative mt-2 h-2">
        <span className="bg-canvas-2 absolute inset-0 rounded-r-[4px]" />
        {value !== null && <span className={cx('absolute inset-y-0 left-0 rounded-r-[4px]', target === undefined ? FILL.ink : good ? FILL.ok : FILL.warn)} style={{ width: `max(3px, ${x(value)})` }} />}
        {target !== undefined && <span className="bg-ink absolute -top-1 h-4 w-0.5" style={{ left: x(target) }} />}
      </div>
      <p className="text-muted mt-1.5 flex justify-between gap-3 text-xs"><span>{note}</span>{target !== undefined && <span className="shrink-0">{targetLabel}</span>}</p>
    </div>
  )
}

/** One square for every case, so a single failure stands out in a wall of passes. */
export function Wall({ items, on, pick }: { items: { id: string; title: string; ok: boolean }[]; on?: string | null; pick: (id: string) => void }) {
  return (
    <div className="flex flex-wrap gap-[3px]">
      {items.map((x) => (
        <Tip key={x.id} text={`${x.ok ? 'Passed' : 'Failed'} · ${x.title}`}>
          <button type="button" aria-label={`${x.id}, ${x.ok ? 'passed' : 'failed'}: ${x.title}`} onClick={() => pick(x.id)} className={cx('grid size-[18px] place-items-center rounded-[3px] transition-transform hover:scale-125', x.ok ? 'bg-ok-mark/85' : 'bg-bad-mark', on === x.id && 'outline-ink outline-2')}>{!x.ok && <span aria-hidden="true" className="text-xs leading-none font-bold text-white">×</span>}</button>
        </Tip>
      ))}
    </div>
  )
}

interface Step { key: string; label: string; value: number; note?: string; to: string }
/** The way a failed delivery is recovered. Few customers reply, so the second half is a zoom: replies are its 100%. Heights are true to scale in each half. */
export function Funnel({ total, contacted, replied, after }: { total: Step; contacted: Step; replied: Step; after: Step[] }) {
  const H = 132
  const share = (n: number, of: number) => (of ? Math.min(1, n / of) : 0)
  const Col = ({ s, h, tone, first }: { s: Step; h: number; tone: string; first?: boolean }) => (
    <Link to={s.to} aria-label={`${s.label}: ${num(s.value)}${s.note ? `, ${s.note}` : ''}`} className="group flex min-w-0 flex-col">
      <span className="text-muted group-hover:text-ink truncate text-sm group-hover:underline">{s.label}</span>
      <span className="sign text-ink text-xl">{num(s.value)}</span>
      <span className="relative mt-2 flex items-end" style={{ height: H }}>
        {s.value ? <span className={cx('w-full transition-[filter] group-hover:brightness-110', first && 'rounded-l-[4px]', tone)} style={{ height: Math.max(3, h * H) }} /> : <span className="hatch border-line-2 w-full rounded-[4px] border border-dashed" style={{ height: H * 0.28 }} />}
      </span>
      <span className="text-muted mt-2 truncate text-xs">{s.note}</span>
    </Link>
  )
  const Join = ({ a, b, tone }: { a: number; b: number; tone: string }) => (
    <span className="flex flex-col justify-end pb-[25px]" aria-hidden="true"><svg viewBox={`0 0 10 ${H}`} preserveAspectRatio="none" className={cx('w-full', tone)} style={{ height: H }}>{b > 0 && a > 0 && <path d={`M0 ${H - Math.max(3, a * H)} L10 ${H - Math.max(3, b * H)} V${H} H0Z`} fill="currentColor" />}</svg></span>
  )
  const base = replied.value
  const steps = [replied, ...after]
  const slice = share(replied.value, contacted.value)
  return (
    <>
      {/* On a phone the same steps lie on their side. */}
      <ol className="space-y-2.5 sm:hidden">
        {[total, contacted, ...steps].map((s, i) => (
          <li key={s.key} className={cx(i === 2 && 'border-sign-2 border-t border-dashed pt-2.5')}><Link to={s.to} className="block">
            <span className="flex items-baseline justify-between gap-3"><span className="text-ink">{s.label}</span><span><span className="text-muted mr-2 text-xs">{s.note}</span><span className="sign text-ink text-lg">{num(s.value)}</span></span></span>
            <span className="mt-1 block">{s.value ? <Bar value={s.value} max={i < 2 ? total.value : base} tone={i === 0 ? 'soft' : i === 1 ? 'ink' : i === 2 ? 'info' : 'ok'} /> : <span className="hatch block h-2 rounded-r-[4px]" />}</span>
          </Link></li>
        ))}
      </ol>
    <div className="overflow-x-auto max-sm:hidden" tabIndex={0} role="region" aria-label="Recovery funnel">
      <div className="grid min-w-[34rem] items-stretch" style={{ gridTemplateColumns: `1fr 0.18fr 1fr 0.55fr ${steps.map((_, i) => (i ? '0.3fr 1fr' : '1fr')).join(' ')}` }}>
        <Col s={total} h={1} tone="bg-line-2" first />
        <Join a={1} b={share(contacted.value, total.value)} tone="text-line" />
        <Col s={contacted} h={share(contacted.value, total.value)} tone="bg-ink-3" />
        <span className="flex flex-col justify-end pb-[25px]" aria-hidden="true">
          <svg viewBox={`0 0 40 ${H}`} preserveAspectRatio="none" className="w-full" style={{ height: H }}>
            {base > 0 && <><path d={`M0 ${H - Math.max(3, slice * H)} L40 0 V${H} H0Z`} fill="var(--color-sign-soft)" /><path d={`M0 ${H - Math.max(3, slice * H)} L40 0 M0 ${H} H40`} stroke="var(--color-sign-2)" strokeWidth="1.5" strokeDasharray="5 4" vectorEffect="non-scaling-stroke" /></>}
          </svg>
        </span>
        {steps.map((s, i) => [
          i > 0 && <Join key={`${s.key}-j`} a={share(steps[i - 1].value, base)} b={share(s.value, base)} tone={i === 1 ? 'text-info-soft' : 'text-ok-soft'} />,
          <Col key={s.key} s={s} h={share(s.value, base)} tone={i === 0 ? 'bg-info-mark' : 'bg-ok-mark'} />,
        ])}
      </div>
    </div>
    </>
  )
}

export const Dot = ({ tone }: { tone: Tone }) => <span aria-hidden="true" className={cx('size-2 shrink-0 rounded-full', toneFill(tone))} />

/** Attempts by hour of the day. The night hours are marked. */
export function Hours({ hours }: { hours: number[] }) {
  const max = Math.max(1, ...hours)
  const at = (h: number) => `${h % 12 || 12} ${h < 12 ? 'am' : 'pm'}`
  return (
    <figure aria-label="Attempts by hour of the day">
      <div className="flex h-32 items-end gap-[2px]">
        {hours.map((n, h) => <Tip key={h} text={`${at(h)}: ${num(n)}`} className="flex h-full flex-1 items-end"><span className={cx('w-full rounded-t-[3px]', h >= 21 || h < 6 ? FILL.warn : FILL.ink)} style={{ height: `${(100 * n) / max}%`, minHeight: n ? 2 : 0 }} /></Tip>)}
      </div>
      <figcaption className="text-muted border-line-2 grid grid-cols-4 border-t pt-1 text-xs"><span>12 am</span><span>6 am</span><span>12 pm</span><span>6 pm</span></figcaption>
    </figure>
  )
}

/** Passed out of played, for every pair of two groups. An empty pair stays empty. */
export function Matrix({ rows, cols, at, pick }: { rows: [string, string][]; cols: [string, string][]; at: (r: string, c: string) => [number, number]; pick: (r: string, c: string) => void }) {
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Results by outcome and language">
      <table className="w-full min-w-[19rem] table-fixed border-separate border-spacing-[2px] text-sm">
        <colgroup><col className="w-28 sm:w-44" />{cols.map(([k]) => <col key={k} />)}</colgroup>
        <thead><tr><th scope="col" className="text-muted text-left text-xs font-medium">Expected outcome</th>{cols.map(([k, l]) => <th key={k} scope="col" className="text-muted pb-1 text-xs font-medium">{l}</th>)}</tr></thead>
        <tbody>{rows.map(([r, label]) => (
          <tr key={r}><th scope="row" className="text-ink pr-2 text-left leading-4 font-normal sm:truncate">{label}</th>{cols.map(([c, l]) => {
            const [ok, n] = at(r, c)
            return <td key={c} className="p-0">{n ? <button type="button" aria-label={`${label}, ${l}: ${ok} of ${n}`} onClick={() => pick(r, c)} className={cx('hover:outline-ink h-7 w-full rounded-[3px] hover:outline-2', ok === n ? 'bg-ok-soft text-ok' : 'bg-bad-soft text-bad font-semibold')}>{ok}/{n}</button> : <span className="bg-canvas block h-7 rounded-[3px]" />}</td>
          })}</tr>
        ))}</tbody>
      </table>
    </div>
  )
}
