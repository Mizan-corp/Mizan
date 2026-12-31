/**
 * A list of records on every screen size: the table where it fits, and where it doesn't, each record as
 * two lines: name and main number, then details and status. A screen gives both; `ResponsiveList`
 * measures the room it has and shows one. A row is quiet: one strong colour at most, for what needs
 * someone, and tapping it opens the record, where all its actions are.
 */
import { Fragment, useLayoutEffect, useRef, useState } from 'react'
import { Check, MoreHorizontal, SlidersHorizontal } from 'lucide-react'
import { Button } from '@/components/kit/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuTrigger } from '@/components/kit/dropdown-menu'
import { Spinner } from '@/components/kit/spinner'
import { useTranslation } from '@/i18n'
import { english } from '@/lib/format'
import { cn } from '@/lib/utils'

/** `tableFrom`: the width in px the table needs to show every column that matters. */
export function ResponsiveList({
  table, tableFrom = 640, children,
}: {
  table: React.ReactNode
  tableFrom?: number
  /** The same records as `ListRow`s, in one `ListRows` or several. */
  children: React.ReactNode
}) {
  const box = useRef<HTMLDivElement>(null)
  const [narrow, setNarrow] = useState(false)
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    const measure = () => setNarrow(el.clientWidth > 0 && el.clientWidth < tableFrom)
    measure()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    return () => observer.disconnect()
  }, [tableFrom])
  return <div ref={box} className="min-w-0">{narrow ? <div className="flex flex-col gap-6">{children}</div> : table}</div>
}

/** Rows that belong together; `heading` when a list has more than one such group (a day's sales). `amountLabel`: what
 *  the number on each row is, where the page doesn't say it: a report's column. */
export function ListRows({ label, heading, amountLabel, children }: { label: string; heading?: string; amountLabel?: string; children: React.ReactNode }) {
  return (
    <section>
      {heading && <h2 className="mb-2 px-1 text-sm font-medium text-muted-foreground">{heading}</h2>}
      {amountLabel && <p className="mb-1.5 px-4 text-end text-[13px] text-muted-foreground">{amountLabel}</p>}
      {/* The role is spoken: Safari drops it from a list without bullets. */}
      <ul role="list" aria-label={heading ? `${label} · ${heading}` : label} className="rounded-xl border border-border/60 bg-card">
        {children}
      </ul>
    </section>
  )
}

/** Pieces of a line that may wrap, each kept whole and in the page's direction, with a dot between two on the same
 *  line. Each brings its dot in the space before it, and that space is cut off where a line starts. */
function Pieces({ of }: { of: React.ReactNode[] }) {
  return (
    <div className="min-w-0 overflow-x-clip">
      <p className="-ms-3">
        {of.filter(Boolean).map((piece, i) => (
          <span key={i} dir={english() ? 'ltr' : 'rtl'} className="relative inline-block ps-3">
            {i > 0 && <span className="absolute start-0 w-3 text-center">{' · '}</span>}{piece}
          </span>
        ))}
      </p>
    </div>
  )
}

export function ListRow({
  title, openLabel, onOpen, pressed, lead, wholeName, wraps, amount, details, wholeDetails, aside,
}: {
  /** Text, not in a `<bdi>` (see `words`). */
  title: React.ReactNode
  /** What the row's button is called: the title in full, and what tells two rows with one title apart. */
  openLabel?: string
  onOpen?: () => void
  /** While records are being chosen: tapping the row chooses it, and this says whether it is. */
  pressed?: boolean
  /** A small picture, or the tick while choosing. */
  lead?: React.ReactNode
  /** The title on up to three lines, for names, which are never cut; `2`: on two, for a description that opening the row shows whole. */
  wholeName?: boolean | 2
  /** Neither the title nor the amount is ever cut: the title takes the lines it needs, and the amount goes under it
      when the two don't fit side by side. For a title that is a sentence (what someone did). */
  wraps?: boolean
  /** The number the list is read for, or the word that stands for it. */
  amount?: React.ReactNode
  /** Written on one line with a dot between them; empty ones are left out. */
  details: React.ReactNode[]
  /** The details on as many lines as they need, each word kept with its number: for a report's amounts, where
   *  one cut short would be a wrong number. `3`: on up to three, for ones whose end matters (a note). */
  wholeDetails?: boolean | 3
  /** The record's status, or a `RowAction`. */
  aside?: React.ReactNode
}) {
  const name = cn('flex min-w-0 font-medium text-foreground ltr:text-left rtl:text-right', wraps ? 'max-w-full flex-auto' : 'flex-1')
  const clamp = wholeName === 2 ? 'line-clamp-2 break-words' : 'line-clamp-3 break-words'
  // Its own direction, so an English name in an Arabic list is cut at its end and not at its start. The
  // browser reads that from the words here, but not from ones inside a <bdi>.
  const words = <span dir="auto" className={cn('min-w-0', wraps ? 'break-words' : wholeName ? clamp : 'truncate')}>{title}</span>
  const lines = (
    <>
      <div className={cn('flex items-baseline gap-x-4 gap-y-1', wraps && 'flex-wrap')}>
        {onOpen ? (
          // The button covers the whole row, so the row opens wherever it is tapped.
          <button type="button" onClick={onOpen} aria-label={openLabel} aria-pressed={pressed}
                  className={cn(name, 'outline-none after:absolute after:inset-0 after:rounded-xl focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-ring')}>
            {words}
          </button>
        ) : <span className={name}>{words}</span>}
        {amount && <span className={cn('font-semibold', wraps ? 'min-w-0 max-w-full break-words' : 'shrink-0')}>{amount}</span>}
      </div>
      <div className="flex items-center justify-between gap-4 text-[13px] text-muted-foreground">
        {wholeDetails === true ? <Pieces of={details} /> : (
          <div className={cn('min-w-0', wholeDetails ? 'line-clamp-3 break-words' : 'truncate')}>
            {details.filter(Boolean).map((d, i) => <Fragment key={i}>{i > 0 && ' · '}{d}</Fragment>)}
          </div>
        )}
        {aside && <div className="shrink-0">{aside}</div>}
      </div>
    </>
  )
  return (
    <li data-slot="list-row" className={cn('relative flex gap-1 border-b border-border/50 px-4 py-4 text-[15px] leading-6 last:border-0', lead ? 'items-center gap-3' : 'flex-col', pressed && 'bg-accent/50')}>
      {lead ? <>{lead}<div className="flex min-w-0 flex-1 flex-col gap-1">{lines}</div></> : lines}
    </li>
  )
}

/** The one thing a row may be waiting for: quiet to look at, 44 px to touch. */
export function RowAction({ className, ...props }: React.ComponentProps<'button'>) {
  return (
    <button type="button" {...props}
            className={cn('relative z-10 inline-flex items-center gap-1.5 rounded-sm font-medium text-foreground underline decoration-border decoration-2 underline-offset-4 outline-none after:absolute after:-inset-x-4 after:-inset-y-3 focus-visible:ring-2 focus-visible:ring-ring [&_svg]:size-4', className)} />
  )
}

/** The numbers above a list, on a phone: the one or two that matter, and the rest as a line of text: `notes`,
 *  each a number with its word, on one line and in the page's direction, so that no number moves to another's word. */
export function ListSummary({ figures, notes }: { figures: { label: string; value: React.ReactNode }[]; notes?: React.ReactNode[] }) {
  return (
    <div className="flex flex-col gap-3 md:hidden">
      <dl className="flex flex-wrap justify-between gap-x-6 gap-y-3">
        {figures.map((f) => (
          <div key={f.label} className="flex flex-col gap-0.5">
            <dt className="text-[13px] text-muted-foreground">{f.label}</dt>
            <dd className="text-xl font-semibold tracking-tight">{f.value}</dd>
          </div>
        ))}
      </dl>
      {notes && <div className="text-[13px] text-muted-foreground"><Pieces of={notes} /></div>}
    </div>
  )
}

/** The «…» of a record, in its table row and beside its title once open; `children`: the menu's groups.
 *  `busy` says what one of its actions is still doing, since the menu closes when it's chosen. */
export function RowMenu({ label, busy, children }: { label: string; busy?: string; children: React.ReactNode }) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger render={<Button variant="ghost" size="icon" className="size-8 max-md:size-11" aria-label={busy ?? label} />}>
        {busy ? <Spinner aria-hidden /> : <MoreHorizontal />}
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-auto min-w-44 max-md:max-h-96 max-md:**:data-[slot=dropdown-menu-item]:min-h-11">
        {children}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

/** The line above a list: its search, and its other filters beside it; on a phone they wait behind a
 *  button that says how many are on. */
export function ListFilters({ search, active, said, children }: {
  search: React.ReactNode
  active: number
  /** On a phone: what is filtered, in words, while the filters themselves are behind the button. */
  said?: React.ReactNode
  children: React.ReactNode
}) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="min-w-0 flex-1 md:flex-none">{search}</div>
      <Button variant="outline" size="icon" className="relative size-11 bg-card text-muted-foreground md:hidden" aria-expanded={open}
              aria-label={active ? `${t('common.filter')} (${active})` : t('common.filter')} onClick={() => setOpen(!open)}>
        <SlidersHorizontal className="size-4" aria-hidden />
        {active > 0 && <span className="num absolute -end-1 -top-1 rounded-full bg-primary px-1.5 text-xs font-semibold text-primary-foreground" aria-hidden>{active}</span>}
      </Button>
      <div className={cn('w-full grid-cols-2 items-end gap-3 md:flex md:w-auto md:flex-wrap', open ? 'grid' : 'hidden')}>{children}</div>
      {active > 0 && said && <div className="w-full text-[13px] text-muted-foreground md:hidden">{said}</div>}
    </div>
  )
}

/** The tick at the start of a phone's row while records are being chosen; the row itself says it is pressed. */
export function PickMark({ on }: { on: boolean }) {
  return (
    <span aria-hidden className={cn('flex size-6 shrink-0 items-center justify-center rounded-md border', on ? 'border-primary bg-primary text-primary-foreground' : 'border-border bg-background')}>
      {on && <Check className="size-4" />}
    </span>
  )
}
