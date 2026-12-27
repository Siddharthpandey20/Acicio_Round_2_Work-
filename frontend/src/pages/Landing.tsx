import { ArrowRight, Check, DoorClosed, MessagesSquare, ShieldCheck, Truck } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { Wordmark, buttonClass, cx } from '../ui'

const STEPS = [
  { icon: DoorClosed, title: 'The delivery fails', who: 'Courier', text: 'Phone switched off, no answer at door' },
  { icon: MessagesSquare, title: 'The customer answers', who: 'Customer, Hinglish', text: 'kal nahi, parso shaam ko aana', lang: 'hi-Latn' },
  { icon: ShieldCheck, title: 'One exact change is agreed', who: 'Agent', text: 'Monday, 28 Dec, shaam. Kya yeh sahi hai?', lang: 'hi-Latn' },
  { icon: Truck, title: 'The TMS accepts it', who: 'TMS receipt', text: 'Re-attempt accepted. Now the customer is told.' },
]
const AREAS = [
  { title: 'Rescue Operations', text: 'Every failed delivery, ranked by what needs a person first.', points: ['Queue with side-by-side inspection', 'Take over, then hand back', 'A receipt for every TMS change'], shot: 'queue', alt: 'The rescue queue with one shipment open for inspection', wide: true },
  { title: 'Recovery Intelligence', text: 'Why parcels fail, and what the courier data hides.', points: ['Failure, language and time patterns', 'Disputed attempts with evidence', 'Exposure, marked as an estimate'], shot: 'intelligence', alt: 'Recovery Intelligence with exposure and failure patterns' },
  { title: 'Agent Lab and FDE Studio', text: 'Prove a change in a simulator, then roll it out step by step.', points: ['Replay every test conversation', 'Shadow, assisted, automated', 'Rollback and emergency stop'], shot: 'studio', alt: 'FDE Studio with the rollout track and integration checks' },
]
// The pictures below the fold are fetched when they come near, one screen at a time.
const Shot = ({ name, alt, eager, className }: { name: string; alt: string; eager?: boolean; className?: string }) => {
  const ref = useRef<HTMLImageElement>(null)
  const [near, setNear] = useState(!!eager)
  useEffect(() => {
    if (near || !ref.current) return
    const seen = new IntersectionObserver((e) => { if (e.some((x) => x.isIntersecting)) setNear(true) }, { rootMargin: '300px' })
    seen.observe(ref.current)
    return () => seen.disconnect()
  }, [near])
  return <img ref={ref} src={near ? `/shots/${name}.webp` : undefined} alt={alt} width={2880} height={1800} fetchPriority={eager ? 'high' : undefined} className={cx('border-line-2 block h-auto w-full rounded-lg border', className)} />
}

export default function Landing() {
  useEffect(() => { document.title = 'Dellivery Rescue Desk' }, [])
  const desk = 'Open the desk'
  const wrap = 'mx-auto w-full max-w-[76rem] px-5 sm:px-8'
  return (
    <div className="bg-card">
      <header className="on-ink bg-ink sticky top-0 z-30 text-white">
        <div className={cx(wrap, 'flex h-15 items-center justify-between gap-4')}>
          <Link to="/" aria-label="Dellivery Rescue Desk, home"><Wordmark light /></Link>
          <nav aria-label="Main" className="flex items-center gap-1 text-sm sm:gap-2">
            <a href="#how" className="px-3 py-2 text-white/75 hover:text-white max-md:hidden">How it works</a>
            <a href="#product" className="px-3 py-2 text-white/75 hover:text-white max-md:hidden">Product</a>
            <Link to="/overview" className="px-3 py-2 font-medium whitespace-nowrap hover:underline">{desk}</Link>
            <Link reloadDocument to="/demo" className={cx(buttonClass('sign', true), 'max-sm:hidden')}>Explore demo</Link>
          </nav>
        </div>
      </header>
      <main>
        <section className="on-ink bg-ink relative overflow-hidden text-white">
          <div className={cx(wrap, 'pt-12 sm:pt-18')}>
            <h1 className="sign max-w-3xl text-[2.625rem] leading-[1.04] tracking-[-0.01em] text-balance text-white sm:text-[4rem]">A failed delivery is not a return yet.</h1>
            <p className="mt-5 max-w-xl text-lg leading-relaxed text-white/80">Rescue Desk writes to the customer in their language, agrees one exact change, and books it in Dellivery's TMS.</p>
            <div className="mt-7 flex flex-wrap items-center gap-3">
              <Link reloadDocument to="/demo" className={cx(buttonClass('sign'), 'h-12 px-6 text-lg')}>Explore demo <ArrowRight size={18} /></Link>
              <Link to="/overview" className="inline-flex h-12 items-center rounded-md border border-white/30 px-6 text-lg font-medium transition-colors hover:border-white">{desk}</Link>
              <span className="text-sm text-white/65 max-sm:w-full sm:ml-2">The demo needs no account. The desk needs a passcode.</span>
            </div>
          </div>
          <div className="relative mt-12 sm:mt-14">
            <div aria-hidden="true" className="bg-card absolute inset-x-0 bottom-0 h-1/3" />
            <div aria-hidden="true" className="centre-line absolute inset-x-0 bottom-1/3 h-1.5" />
            <figure className={cx(wrap, 'relative')}>
              <Shot name="overview" eager alt="The Rescue Desk overview: main numbers, recovery funnel and cases that need attention" className="shadow-(--shadow-pop)" />
              <figcaption className="text-muted mt-3 text-sm">The working product. Shipments and customer replies on this page are synthetic.</figcaption>
            </figure>
          </div>
        </section>

        <section id="how" className={cx(wrap, 'scroll-mt-20 pt-20 sm:pt-24')}>
          <h2 className="sign text-[2rem] leading-9 sm:text-[2.5rem] sm:leading-11">How a parcel is rescued</h2>
          <ol className="relative mt-9 grid gap-y-8 md:grid-cols-4">
            {STEPS.map((s, i) => (
              <li key={s.title} className="relative grid grid-cols-[3rem_minmax(0,1fr)] gap-x-4 md:block md:pr-8">
                {i < STEPS.length - 1 && <span aria-hidden="true" className="bg-ink absolute max-md:top-11 max-md:bottom-[-2rem] max-md:left-[1.3125rem] max-md:w-[3px] md:top-[1.3125rem] md:right-0 md:left-11 md:h-[3px]" />}
                <span className={cx('relative z-10 grid size-11 place-items-center rounded-full', i === STEPS.length - 1 ? 'bg-sign text-ink' : 'bg-ink text-white')}><s.icon size={20} strokeWidth={1.9} aria-hidden="true" /></span>
                <div className="md:mt-4"><h3 className="sign text-xl">{s.title}</h3><p className="text-muted mt-2 text-xs">{s.who}</p><p lang={s.lang} className="text-ink mt-0.5">{s.text}</p></div>
              </li>
            ))}
          </ol>
        </section>

        <section id="product" aria-label="Product" className={cx(wrap, 'scroll-mt-20 pt-20 sm:pt-24')}>
          {AREAS.map((a) => {
            const words = <div><h2 className="sign text-[1.75rem] leading-8 sm:text-[2rem] sm:leading-9">{a.title}</h2><p className="text-body mt-2 text-lg">{a.text}</p></div>
            const list = <ul className="space-y-1.5">{a.points.map((p) => <li key={p} className="text-ink flex items-center gap-2.5"><Check size={16} strokeWidth={2.5} aria-hidden="true" className="shrink-0" />{p}</li>)}</ul>
            return a.wide ? (
              <article key={a.title} className="border-line border-t py-12"><div className="mb-7 grid items-end gap-x-10 gap-y-4 md:grid-cols-[minmax(0,1fr)_auto]">{words}{list}</div><Shot name={a.shot} alt={a.alt} /></article>
            ) : (
              <article key={a.title} className="border-line grid items-center gap-x-12 gap-y-7 border-t py-12 lg:grid-cols-[19rem_minmax(0,1fr)]"><div className="space-y-5">{words}{list}</div><Shot name={a.shot} alt={a.alt} /></article>
            )
          })}
        </section>

        <section className="on-ink bg-ink mt-8 text-white">
          <div className="centre-line h-1.5" aria-hidden="true" />
          <div className={cx(wrap, 'grid items-center gap-8 py-14 md:grid-cols-[minmax(0,1fr)_auto]')}>
            <div><h2 className="sign text-[2rem] leading-9 text-white sm:text-[2.5rem] sm:leading-11">Play the customer. Try to confuse it.</h2><p className="mt-3 text-white/75">English, Hindi, Hinglish or Tamil. You see each decision and the TMS receipt as they happen.</p></div>
            <Link reloadDocument to="/demo" className={cx(buttonClass('sign'), 'h-12 px-6 text-lg')}>Explore demo <ArrowRight size={18} /></Link>
          </div>
        </section>
      </main>
      <footer className="on-ink bg-ink border-t border-white/10 text-sm text-white/65"><div className={cx(wrap, 'flex flex-wrap items-center justify-between gap-3 py-5')}><Wordmark light size={22} /><span>Demo customers, parcels and replies are synthetic. Bookings go to a TMS sandbox.</span></div></footer>
    </div>
  )
}
