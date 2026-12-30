
import type { LucideIcon } from 'lucide-react'
import { AlertTriangle, Inbox, RotateCcw, Search, X } from 'lucide-react'
import { Button } from '@/components/kit/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/kit/card'
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/kit/empty'
import { InputGroup, InputGroupAddon, InputGroupInput } from '@/components/kit/input-group'
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from '@/components/kit/select'
import { Skeleton } from '@/components/kit/skeleton'
import { useTranslation } from '@/i18n'
import { english, formatMoney, formatNumber, pound, signedMoney } from '@/lib/format'
import { sound } from '@/lib/sound'
import { cn } from '@/lib/utils'

export function Money({ value, sign, className, currency = true }: {
  value: number | string
  sign?: '+' | '−'
  className?: string
  /** The workspace's currency where the screen has it; `true` is the pound. */
  currency?: boolean | string
}) {
  return (
    // Its own direction: inside a `num` cell it would take the cell's, and «ج.م» would come before the number.
    <span dir={english() ? 'ltr' : 'rtl'} className={cn('inline-flex items-baseline gap-1 whitespace-nowrap', className)}>
      <span className="num">{sign ? signedMoney(sign, value) : formatMoney(value)}</span>
      {currency && <span className="font-sans text-xs font-normal text-muted-foreground">{currency === true ? pound() : currency}</span>}
    </span>
  )
}

export function Num({ value, className }: { value: number | string; className?: string }) {
  return <span className={cn('num', className)}>{typeof value === 'number' ? formatNumber(value) : value}</span>
}

export function PageHeader({
  title,
  description,
  actions,
  beside,
}: {
  title: string
  description?: string
  actions?: React.ReactNode
  /** The actions are one small button on a phone: it stays beside the title. */
  beside?: boolean
}) {
  return (
    <div className={cn('flex gap-3 sm:flex-row sm:items-end sm:justify-between', beside ? 'justify-between' : description ? 'flex-col' : 'flex-wrap items-center justify-between')}>
      <div className="flex flex-col gap-1">
        <h1 className="text-balance text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="text-pretty text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2 max-md:[&_a]:h-11 max-md:[&_button]:h-11">{actions}</div>}
    </div>
  )
}

export function StatCard({
  label,
  value,
  hint,
  icon: Icon,
  tone = 'default',
  className,
}: {
  label: string
  value: React.ReactNode
  hint?: React.ReactNode
  icon?: LucideIcon
  tone?: 'default' | 'success' | 'warning' | 'destructive'
  className?: string
}) {
  return (
    <div className={cn(
      "flex min-w-0 flex-col justify-between rounded-xl border border-border bg-card p-3 sm:p-4 shadow-xs transition-shadow hover:shadow-sm",
      tone === 'warning' && 'border-amber-500/30 bg-amber-500/[0.03]',
      tone === 'destructive' && 'border-destructive/30 bg-destructive/[0.03]',
      tone === 'success' && 'border-emerald-500/30 bg-emerald-500/[0.03]',
      className
    )}>
      <div className="flex items-center justify-between text-muted-foreground">
        <span className="text-xs font-medium">{label}</span>
        {Icon && (
          <div className={cn(
            "flex size-7 items-center justify-center rounded-lg bg-secondary text-secondary-foreground",
            tone === 'success' && 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400',
            tone === 'warning' && 'bg-amber-500/15 text-amber-600 dark:text-amber-400',
            tone === 'destructive' && 'bg-destructive/15 text-destructive-ink'
          )}>
            <Icon className="size-3.5" aria-hidden />
          </div>
        )}
      </div>
      <div className="mt-2">
        <div className="text-lg font-bold tracking-tight text-foreground sm:text-2xl">{value}</div>
        {hint && <p className="mt-1 text-xs text-muted-foreground">{hint}</p>}
      </div>
    </div>
  )
}

type ListStateProps = {
  status: 'loading' | 'error' | 'ready'
  isEmpty: boolean
  onRetry: () => void
  emptyTitle: string
  emptyDescription: string
  emptyIcon?: LucideIcon
  emptyAction?: React.ReactNode
  skeleton?: 'table' | 'grid'
  children: React.ReactNode
}

export function ListState({
  status,
  isEmpty,
  onRetry,
  emptyTitle,
  emptyDescription,
  emptyIcon: EmptyIcon = Inbox,
  emptyAction,
  skeleton = 'table',
  children,
}: ListStateProps) {
  const { t } = useTranslation()
  if (status === 'loading') {
    return skeleton === 'grid' ? (
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-4" aria-busy="true" aria-label={t('common.loadingShort')}>
        {Array.from({ length: 8 }).map((_, i) => (
          <Skeleton key={i} className="aspect-[4/5] rounded-xl" />
        ))}
      </div>
    ) : (
      <div className="flex flex-col gap-2" aria-busy="true" aria-label={t('common.loadingShort')}>
        <Skeleton className="h-10 w-full" />
        {Array.from({ length: 6 }).map((_, i) => (
          <Skeleton key={i} className="h-12 w-full" />
        ))}
      </div>
    )
  }

  if (status === 'error') {
    return (
      <Empty className="border border-dashed">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <AlertTriangle className="text-destructive-ink" />
          </EmptyMedia>
          <EmptyTitle>{t('common.loadFailed')}</EmptyTitle>
          <EmptyDescription>{t('common.loadFailedHint')}</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button variant="outline" onClick={onRetry}>
            <RotateCcw data-icon="inline-start" />
            {t('common.retry')}
          </Button>
        </EmptyContent>
      </Empty>
    )
  }

  if (isEmpty) {
    return (
      <Empty className="border border-dashed">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <EmptyIcon />
          </EmptyMedia>
          <EmptyTitle>{emptyTitle}</EmptyTitle>
          <EmptyDescription>{emptyDescription}</EmptyDescription>
        </EmptyHeader>
        {emptyAction && <EmptyContent>{emptyAction}</EmptyContent>}
      </Empty>
    )
  }

  return <>{children}</>
}

export function SearchField({
  value,
  onChange,
  placeholder,
  className,
  label,
}: {
  value: string
  onChange: (v: string) => void
  placeholder: string
  className?: string
  label?: string
}) {
  const { t } = useTranslation()
  return (
    <InputGroup className={cn('h-9 w-full bg-card max-md:h-11 sm:w-72', className)}>
      <InputGroupInput
        type="search"
        className="h-full [&::-webkit-search-cancel-button]:hidden"
        aria-label={label ?? t('common.search')}
        placeholder={placeholder}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
      <InputGroupAddon>
        {value ? (
          <button
            type="button"
            onClick={() => {
              sound.click();
              onChange('');
            }}
            className="grid size-6 place-items-center rounded text-muted-foreground transition-colors hover:text-foreground cursor-pointer max-md:size-11"
            aria-label={t('common.clearSearch')}
          >
            <X className="size-3.5" />
          </button>
        ) : (
          <Search />
        )}
      </InputGroupAddon>
    </InputGroup>
  )
}

export type Option = { value: string; label: string }

export function SimpleSelect({
  value,
  onValueChange,
  options,
  placeholder,
  label,
  className,
  id,
}: {
  value: string
  onValueChange: (v: string) => void
  options: Option[]
  placeholder?: string
  label?: string
  className?: string
  id?: string
}) {
  return (
    <Select items={options} value={value} onValueChange={(v) => v !== null && onValueChange(String(v))}>
      <SelectTrigger id={id} aria-label={label} className={cn('min-w-40', className)}>
        <SelectValue placeholder={placeholder} />
      </SelectTrigger>
      <SelectContent>
        <SelectGroup>
          {options.map((o) => (
            <SelectItem key={o.value} value={o.value}>
              {o.label}
            </SelectItem>
          ))}
        </SelectGroup>
      </SelectContent>
    </Select>
  )
}

const STATUS_VARIANT: Record<string, 'success' | 'due' | 'warning' | 'destructive' | 'info' | 'secondary' | 'outline'> = {
  مكتملة: 'success',
  مدفوعة: 'success',
  مدفوع: 'success',
  معتمد: 'success',
  مفتوحة: 'success',
  آجل: 'warning',
  متبقي: 'due',
  'عرض سعر': 'info',
  'مرتجع كلي': 'destructive',
  محسوب: 'info',
  'بانتظار الاعتماد': 'warning',
  مغلقة: 'secondary',
  مقفلة: 'secondary',
  مستلم: 'success',
  حاضر: 'success',
  نشط: 'success',
  إيراد: 'success',
  آجلة: 'warning',
  'قيد النقل': 'info',
  مرسل: 'info',
  'مستلم جزئيًا': 'warning',
  'مرتجع جزئي': 'warning',
  متأخر: 'warning',
  إجازة: 'info',
  مسودة: 'secondary',
  ملغاة: 'destructive',
  ملغي: 'destructive',
  مرفوض: 'destructive',
  غائب: 'destructive',
  موقوف: 'destructive',
  مصروف: 'destructive',
  'مستند مرتجع': 'destructive',
  'مرتجعة بالكامل': 'destructive',
  'مرتجعة جزئياً': 'warning',
  // API (English) statuses from the backend
  confirmed: 'success',
  paid: 'success',
  received: 'success',
  approved: 'success',
  submitted: 'info',
  active: 'success',
  present: 'success',
  credit: 'warning',
  partial: 'warning',
  delayed: 'warning',
  draft: 'secondary',
  closed: 'secondary',
  quotation: 'info',
  cancelled: 'destructive',
  rejected: 'destructive',
  returned: 'destructive',
  suspended: 'destructive',
}

const STATUS_PILL: Record<string, string> = {
  success: 'bg-success/15 text-success-ink',
  // Money still owed: solid, so it is what the eye finds in a list.
  due: 'bg-warning text-warning-foreground',
  warning: 'bg-warning/20 text-warning-ink',
  destructive: 'bg-destructive/15 text-destructive-ink',
  info: 'bg-chart-4/15 text-chart-4',
  secondary: 'bg-secondary text-secondary-foreground',
  outline: 'border border-border text-muted-foreground',
}

/** `label`: the status in the screen's words, when `status` (what the colour goes by) isn't them.
 *  `tone`: the colour, for a module's own words. */
export function StatusBadge({ status, label = status, tone }: { status: string; label?: string; tone?: 'success' | 'due' | 'warning' | 'destructive' | 'info' | 'secondary' }) {
  const variant = tone ?? STATUS_VARIANT[status] ?? 'outline'
  return (
    <span className={cn('inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-semibold', STATUS_PILL[variant])}>
      <span className="size-1.5 shrink-0 rounded-full bg-current opacity-70" aria-hidden />
      {label}
    </span>
  )
}

export function TableShell({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <div className={cn("overflow-x-auto rounded-xl border border-border bg-card shadow-xs", className)}>
      {children}
    </div>
  )
}

/* ── KPI tile — colored icon square, value, real delta, optional sparkline ── */
import { TrendingDown, TrendingUp } from 'lucide-react'

export function KpiTile({
  label, value, icon: Icon, tone = 'default', hint, spark,
}: {
  label: string
  value: React.ReactNode
  icon?: LucideIcon
  tone?: 'default' | 'success' | 'warning' | 'destructive' | 'info'
  hint?: React.ReactNode
  spark?: React.ReactNode
}) {
  return (
    <Card size="sm">
      <CardHeader>
        <CardDescription className="flex items-center justify-between gap-2">
          <span>{label}</span>
          {Icon && (
            <span
              className={cn(
                'grid size-10 place-items-center rounded-lg',
                tone === 'success' && 'bg-success/15 text-success-ink',
                tone === 'warning' && 'bg-warning/20 text-warning-ink',
                tone === 'destructive' && 'bg-destructive/12 text-destructive-ink',
                tone === 'info' && 'bg-chart-4/15 text-chart-4',
              )}
            >
              <Icon className="size-5" aria-hidden />
            </span>
          )}
        </CardDescription>
        <CardTitle className="flex items-end justify-between gap-2">
          <span className="text-2xl font-semibold tracking-tight">{value}</span>
          {spark}
        </CardTitle>
      </CardHeader>
      {hint && <CardContent className="text-xs text-muted-foreground">{hint}</CardContent>}
    </Card>
  )
}

export function Delta({ percent }: { percent: number | null }) {
  if (percent === null || !Number.isFinite(percent)) return null
  const up = percent >= 0
  return (
    <span className={cn('inline-flex items-center gap-1 text-xs font-semibold', up ? 'text-success-ink' : 'text-destructive-ink')}>
      {up ? <TrendingUp className="size-3.5" aria-hidden /> : <TrendingDown className="size-3.5" aria-hidden />}
      <span className="num">{up ? '+' : ''}{percent.toFixed(0)}%</span>
    </span>
  )
}

/* ── Table footer — pagination + rows-per-page (list screens) ── */
export function TablePagination({
  page, pages, onPage, pageSize, onPageSize,
}: {
  page: number
  pages: number
  onPage: (p: number) => void
  pageSize: number
  onPageSize: (n: number) => void
}) {
  const { t } = useTranslation()
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 text-sm text-muted-foreground pt-1">
      <span>
        {t('common.page')} <span className="num font-semibold text-foreground">{page}</span> {t('common.of')} <span className="num font-semibold">{Math.max(pages, 1)}</span>
      </span>
      <div className="flex items-center gap-3">
        <label className="flex items-center gap-2 text-xs">
          <span>{t('common.rowsPerPage')}</span>
          <select
            className="num h-8 rounded-md border border-input bg-card px-2 text-xs font-medium max-md:h-11 outline-none focus-visible:ring-2 focus-visible:ring-ring"
            value={pageSize}
            onChange={(e) => {
              sound.click();
              onPageSize(Number(e.target.value));
            }}
            aria-label={t('common.rowsPerPageLabel')}
          >
            {[10, 25, 50, 100].map((n) => <option key={n} value={n} className="num">{n}</option>)}
          </select>
        </label>
        <div className="flex items-center gap-1.5">
          <Button
            variant="outline"
            size="sm"
            className="tactile-btn h-8 px-3 text-xs max-md:h-11 max-md:px-4"
            disabled={page <= 1}
            onClick={() => {
              sound.click();
              onPage(page - 1);
            }}
          >
            {t('common.previous')}
          </Button>
          <Button
            variant="outline"
            size="sm"
            className="tactile-btn h-8 px-3 text-xs max-md:h-11 max-md:px-4"
            disabled={page >= pages}
            onClick={() => {
              sound.click();
              onPage(page + 1);
            }}
          >
            {t('common.next')}
          </Button>
        </div>
      </div>
    </div>
  )
}
