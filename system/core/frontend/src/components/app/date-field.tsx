/**
 * A date, picked from a calendar in the page's language: «20 ديسمبر 2026», where the browser's own field
 * writes 12/20/2026 whatever the language. The value is "YYYY-MM-DD", and "" is no date.
 *
 * The week starts on Saturday. In the calendar the arrow keys move a day or a week (left is the next day
 * in Arabic), Page Up and Page Down a month, Home and End to the ends of the week; Enter picks and Escape closes.
 */
import { useEffect, useId, useRef, useState } from 'react'
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react'
import { Button } from '@/components/kit/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/kit/popover'
import { date, daysFrom, english, longDate, monthYear, today, weekday } from '@/lib/format'
import { cn } from '@/lib/utils'

const WEEK = 7
const dayOf = (iso: string) => Number(iso.slice(8))
/** Days since the Saturday before it, or on it. */
const intoWeek = (iso: string) => (new Date(`${iso}T12:00:00Z`).getUTCDay() + 1) % WEEK

/** The same day `n` months away, or that month's last when it is shorter. */
export function monthsFrom(iso: string, n: number): string {
  const first = new Date(`${iso.slice(0, 7)}-01T12:00:00Z`)
  first.setUTCMonth(first.getUTCMonth() + n)
  const start = first.toISOString().slice(0, 10)
  const same = daysFrom(start, dayOf(iso) - 1)
  return same.slice(0, 7) === start.slice(0, 7) ? same : daysFrom(same, -dayOf(same))
}

/** The weeks a month's calendar shows, whole: the days around it belong to its neighbours. */
export function weeksOf(iso: string): string[][] {
  const first = `${iso.slice(0, 7)}-01`
  const start = daysFrom(first, -intoWeek(first))
  const weeks: string[][] = []
  for (let from = start; weeks.length === 0 || from.slice(0, 7) === iso.slice(0, 7); from = daysFrom(from, WEEK)) {
    weeks.push(Array.from({ length: WEEK }, (_, i) => daysFrom(from, i)))
  }
  return weeks
}

interface Props {
  value: string
  onChange: (value: string) => void
  id?: string
  /** The first and the last day that can be picked. */
  min?: string
  max?: string
  /** What the field says without a date. */
  placeholder?: string
  /** Offers to take the date off. */
  clearable?: boolean
  disabled?: boolean
  className?: string
  'aria-label'?: string
}

export function DateField({ value, onChange, id, min, max, placeholder, clearable, disabled, className, 'aria-label': label }: Props) {
  const en = english()
  const [open, setOpen] = useState(false)
  const pick = (v: string) => { onChange(v); setOpen(false) }
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger id={id} disabled={disabled} aria-label={label && (value ? `${label}: ${date(value)}` : label)}
                      className={cn('flex h-9 w-full min-w-0 items-center justify-between gap-2 rounded-md border border-input bg-card px-3 text-start text-sm shadow-xs outline-none transition-[color,box-shadow] focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/30 disabled:opacity-50', className)}>
        <span className={cn('truncate', !value && 'text-muted-foreground')}>{value ? date(value) : placeholder ?? (en ? 'Choose a day' : 'اختار يوم')}</span>
        <CalendarDays className="size-4 shrink-0 text-muted-foreground" aria-hidden />
      </PopoverTrigger>
      <PopoverContent align="start" className="w-auto max-w-[calc(100vw-1rem)] p-3" aria-label={en ? 'Choose a day' : 'اختار يوم'}>
        <Calendar value={value} min={min} max={max} onPick={pick} />
        {clearable && value && (
          <Button variant="ghost" size="sm" className="self-start max-md:h-11" onClick={() => pick('')}>{en ? 'Clear' : 'امسح التاريخ'}</Button>
        )}
      </PopoverContent>
    </Popover>
  )
}

function Calendar({ value, min, max, onPick }: { value: string; min?: string; max?: string; onPick: (v: string) => void }) {
  const en = english(), now = today(), title = useId()
  const within = (iso: string) => (min && iso < min ? min : max && iso > max ? max : iso)
  const [at, setAt] = useState(() => within(value || now)) // the day the keyboard is on; its month is the one shown
  const grid = useRef<HTMLTableElement>(null)
  const byKey = useRef(true) // the first day is focused as the calendar opens; after the month's arrows the focus stays on them
  useEffect(() => {
    if (byKey.current) grid.current?.querySelector<HTMLButtonElement>('[tabindex="0"]')?.focus()
    byKey.current = false
  }, [at])

  const go = (to: string) => { byKey.current = true; setAt(within(to)) }
  const onKeyDown = (e: React.KeyboardEvent) => {
    const next = getComputedStyle(e.currentTarget).direction === 'rtl' ? -1 : 1
    const to = {
      ArrowRight: () => daysFrom(at, next), ArrowLeft: () => daysFrom(at, -next), ArrowDown: () => daysFrom(at, WEEK), ArrowUp: () => daysFrom(at, -WEEK),
      PageDown: () => monthsFrom(at, 1), PageUp: () => monthsFrom(at, -1),
      Home: () => daysFrom(at, -intoWeek(at)), End: () => daysFrom(at, WEEK - 1 - intoWeek(at)),
    }[e.key]
    if (!to) return
    e.preventDefault()
    go(to())
  }
  const month = at.slice(0, 7), weeks = weeksOf(at)
  const turn = (by: 1 | -1, name: string) => {
    const Icon = by === 1 ? ChevronLeft : ChevronRight // as an Arabic page turns; English mirrors it
    const to = within(monthsFrom(at, by))
    return (
      <Button variant="ghost" size="icon" className="size-9 max-md:size-11" aria-label={name} disabled={to.slice(0, 7) === month} onClick={() => setAt(to)}>
        <Icon className="size-4 ltr:rotate-180" />
      </Button>
    )
  }
  return (
    <div>
      <div className="mb-1 flex items-center justify-between gap-2">
        {turn(-1, en ? 'Month before' : 'الشهر اللي قبله')}
        <h2 id={title} className="text-sm font-semibold" aria-live="polite">{monthYear(at)}</h2>
        {turn(1, en ? 'Month after' : 'الشهر اللي بعده')}
      </div>
      <table ref={grid} role="grid" aria-labelledby={title} className="border-collapse" onKeyDown={onKeyDown}>
        <thead>
          <tr>{weeks[0].map((d) => <th key={d} scope="col" abbr={weekday(d)} className="h-8 text-center text-xs font-medium text-muted-foreground">{weekday(d, true)}</th>)}</tr>
        </thead>
        <tbody>
          {weeks.map((week) => (
            <tr key={week[0]}>
              {week.map((d) => {
                const chosen = d === value
                return (
                  <td key={d} role="gridcell" aria-selected={chosen} className="p-0.5">
                    <button type="button" tabIndex={d === at ? 0 : -1} disabled={d !== within(d)} onClick={() => onPick(d)}
                            aria-label={longDate(d)} aria-current={d === now ? 'date' : undefined}
                            className={cn('num grid size-9 place-items-center rounded-md text-sm outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-35 max-md:size-11',
                              d.slice(0, 7) !== month && 'text-muted-foreground', d === now && !chosen && 'font-bold text-primary underline underline-offset-4',
                              chosen && 'bg-primary font-semibold text-primary-foreground hover:bg-primary')}>
                      {dayOf(d)}
                    </button>
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
