import { forwardRef, type ButtonHTMLAttributes, type HTMLAttributes, type ReactNode } from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { AlertTriangle, CheckCircle2, Info, Loader2, RefreshCw, X, XCircle } from 'lucide-react'
import { cn } from '../lib/format'

/* ------------------------------- Button ------------------------------- */
type ButtonVariant = 'primary' | 'secondary' | 'outline' | 'ghost' | 'danger' | 'success'
type ButtonSize = 'sm' | 'md' | 'lg' | 'icon'

const buttonVariants: Record<ButtonVariant, string> = {
  primary: 'bg-brand text-[#100d1c] font-semibold hover:bg-brandh shadow-[0_8px_24px_-10px_rgba(152,117,245,0.8)]',
  secondary: 'bg-elevated text-ink border border-line hover:bg-[#2a2639] hover:border-[#443c5b]',
  outline: 'bg-transparent text-ink border border-line hover:bg-elevated hover:border-brand/40',
  ghost: 'bg-transparent text-sec hover:text-ink hover:bg-elevated',
  danger: 'bg-bad/10 text-bad border border-bad/30 hover:bg-bad/20',
  success: 'bg-ok/10 text-ok border border-ok/30 hover:bg-ok/20',
}
const buttonSizes: Record<ButtonSize, string> = {
  sm: 'h-8 px-3 text-xs gap-1.5 rounded-lg',
  md: 'h-10 px-4 text-sm gap-2 rounded-[9px]',
  lg: 'h-11 px-5 text-sm gap-2 rounded-[10px]',
  icon: 'h-9 w-9 rounded-lg',
}

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant
  size?: ButtonSize
  loading?: boolean
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { className, variant = 'primary', size = 'md', loading, disabled, children, ...props },
  ref,
) {
  return (
    <button
      ref={ref}
      disabled={disabled || loading}
      className={cn(
        'inline-flex select-none items-center justify-center whitespace-nowrap font-medium transition-all duration-150 active:scale-[0.985] disabled:pointer-events-none disabled:opacity-45',
        buttonVariants[variant],
        buttonSizes[size],
        className,
      )}
      {...props}
    >
      {loading && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
      {children}
    </button>
  )
})

/* -------------------------------- Card -------------------------------- */
export function Card({ className, children, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={cn('rounded-xl border border-line bg-surface', className)} {...props}>
      {children}
    </div>
  )
}

export function CardHeader({ title, subtitle, action, icon, className }: { title: ReactNode; subtitle?: ReactNode; action?: ReactNode; icon?: ReactNode; className?: string }) {
  return (
    <div className={cn('flex items-start justify-between gap-3 px-5 pt-4 pb-3', className)}>
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          {icon && <span className="text-brand">{icon}</span>}
          <h3 className="truncate text-[15px] font-semibold tracking-[-0.01em] text-ink">{title}</h3>
        </div>
        {subtitle && <div className="mt-0.5 text-xs leading-relaxed text-sec">{subtitle}</div>}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  )
}

/* ------------------------------- Badge -------------------------------- */
type BadgeTone = 'neutral' | 'brand' | 'ok' | 'warn' | 'bad' | 'info' | 'outline'
const badgeTones: Record<BadgeTone, string> = {
  neutral: 'bg-elevated text-sec border-line',
  brand: 'bg-brandm/70 text-[#cdbdff] border-brand/30',
  ok: 'bg-ok/10 text-ok border-ok/30',
  warn: 'bg-warn/10 text-warn border-warn/30',
  bad: 'bg-bad/10 text-bad border-bad/30',
  info: 'bg-info/10 text-info border-info/25',
  outline: 'bg-transparent text-sec border-line',
}

export function Badge({ tone = 'neutral', className, children, dot }: { tone?: BadgeTone; className?: string; children: ReactNode; dot?: boolean }) {
  return (
    <span className={cn('inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium leading-5', badgeTones[tone], className)}>
      {dot && <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden />}
      {children}
    </span>
  )
}

/* ------------------------------ Feedback ------------------------------ */
export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn('h-4 w-4 animate-spin text-brand', className)} aria-hidden />
}

export function LoadingBlock({ label = 'Loading…', className }: { label?: string; className?: string }) {
  return (
    <div className={cn('flex min-h-[160px] flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-line/80 bg-surface/40 p-8 text-sm text-sec', className)}>
      <Spinner className="h-5 w-5" />
      <span>{label}</span>
    </div>
  )
}

export function ErrorBlock({ title = 'Something went wrong', message, onRetry, className }: { title?: string; message?: string; onRetry?: () => void; className?: string }) {
  return (
    <div className={cn('flex min-h-[160px] flex-col items-center justify-center gap-3 rounded-xl border border-bad/25 bg-bad/[0.04] p-8 text-center', className)}>
      <div className="flex h-10 w-10 items-center justify-center rounded-full bg-bad/10 text-bad">
        <AlertTriangle className="h-5 w-5" />
      </div>
      <div>
        <div className="text-sm font-semibold text-ink">{title}</div>
        {message && <div className="mx-auto mt-1 max-w-md text-xs leading-relaxed text-sec">{message}</div>}
      </div>
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          <RefreshCw className="h-3.5 w-3.5" /> Try again
        </Button>
      )}
    </div>
  )
}

export function EmptyState({ icon, title, message, action, className }: { icon?: ReactNode; title: string; message?: string; action?: ReactNode; className?: string }) {
  return (
    <div className={cn('flex min-h-[180px] flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-line bg-surface/40 p-8 text-center', className)}>
      {icon && <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-line bg-elevated text-brand">{icon}</div>}
      <div>
        <div className="text-sm font-semibold text-ink">{title}</div>
        {message && <div className="mx-auto mt-1 max-w-md text-xs leading-relaxed text-sec">{message}</div>}
      </div>
      {action}
    </div>
  )
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn('animate-pulse rounded-lg bg-elevated/80', className)} />
}

/* ------------------------------- Modal -------------------------------- */
export function Modal({
  open, onOpenChange, title, description, children, footer, size = 'md', className,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: ReactNode
  description?: ReactNode
  children: ReactNode
  footer?: ReactNode
  size?: 'sm' | 'md' | 'lg' | 'xl'
  className?: string
}) {
  const widths = { sm: 'max-w-md', md: 'max-w-xl', lg: 'max-w-3xl', xl: 'max-w-5xl' }
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/65 backdrop-blur-[3px] data-[state=open]:animate-fade-up" />
        <Dialog.Content
          className={cn(
            'fixed left-1/2 top-1/2 z-50 flex max-h-[90vh] w-[calc(100vw-2rem)] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-2xl border border-line bg-elevated shadow-[0_40px_90px_-20px_rgba(0,0,0,0.8)]',
            widths[size],
            className,
          )}
          aria-describedby={description ? undefined : undefined}
        >
          <div className="flex items-start justify-between gap-4 border-b border-line px-6 py-4">
            <div>
              <Dialog.Title className="text-base font-semibold text-ink">{title}</Dialog.Title>
              {description && <Dialog.Description className="mt-1 text-xs leading-relaxed text-sec">{description}</Dialog.Description>}
            </div>
            <Dialog.Close asChild>
              <button className="rounded-lg p-1.5 text-sec transition hover:bg-surface hover:text-ink" aria-label="Close dialog">
                <X className="h-4 w-4" />
              </button>
            </Dialog.Close>
          </div>
          <div className="scrollbar-thin flex-1 overflow-y-auto px-6 py-4">{children}</div>
          {footer && <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line bg-surface/50 px-6 py-3">{footer}</div>}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

/* ------------------------------- Drawer ------------------------------- */
export function Drawer({
  open, onOpenChange, title, description, children, footer, width = 'max-w-xl',
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: ReactNode
  description?: ReactNode
  children: ReactNode
  footer?: ReactNode
  width?: string
}) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60 backdrop-blur-[2px]" />
        <Dialog.Content
          className={cn(
            'fixed inset-x-0 bottom-0 z-50 flex max-h-[88vh] w-full flex-col overflow-hidden rounded-t-2xl border border-line bg-elevated shadow-2xl sm:inset-y-0 sm:left-auto sm:right-0 sm:h-full sm:max-h-none sm:w-[92vw] sm:rounded-none sm:rounded-l-2xl',
            width,
          )}
        >
          <div className="flex items-start justify-between gap-4 border-b border-line px-5 py-4">
            <div className="min-w-0">
              <Dialog.Title className="truncate text-base font-semibold text-ink">{title}</Dialog.Title>
              {description && <Dialog.Description className="mt-0.5 text-xs text-sec">{description}</Dialog.Description>}
            </div>
            <Dialog.Close asChild>
              <button className="rounded-lg p-1.5 text-sec transition hover:bg-surface hover:text-ink" aria-label="Close panel">
                <X className="h-4 w-4" />
              </button>
            </Dialog.Close>
          </div>
          <div className="scrollbar-thin flex-1 overflow-y-auto px-5 py-4">{children}</div>
          {footer && <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line bg-surface/50 px-5 py-3">{footer}</div>}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

/* ------------------------------ Segmented ----------------------------- */
export function Segmented<T extends string>({ value, onChange, options, className, size = 'md' }: { value: T; onChange: (value: T) => void; options: { value: T; label: ReactNode; count?: number }[]; className?: string; size?: 'sm' | 'md' }) {
  return (
    <div className={cn('inline-flex max-w-full flex-wrap items-center gap-0.5 rounded-[10px] border border-line bg-surface p-0.5', className)} role="tablist">
      {options.map((opt) => (
        <button
          key={opt.value}
          role="tab"
          aria-selected={value === opt.value}
          onClick={() => onChange(opt.value)}
          className={cn(
            'inline-flex items-center gap-1.5 rounded-lg font-medium transition-colors',
            size === 'sm' ? 'h-7 px-2.5 text-[11px]' : 'h-8 px-3 text-xs',
            value === opt.value ? 'bg-brandm text-[#ded3ff] shadow-sm' : 'text-sec hover:bg-elevated hover:text-ink',
          )}
        >
          {opt.label}
          {opt.count !== undefined && <span className={cn('rounded-full px-1.5 text-[10px]', value === opt.value ? 'bg-brand/20 text-[#d7caff]' : 'bg-elevated text-mut')}>{opt.count}</span>}
        </button>
      ))}
    </div>
  )
}

/* ------------------------------ Misc UI ------------------------------- */
export function ProgressBar({ value, tone = 'brand', className }: { value: number; tone?: 'brand' | 'ok' | 'warn' | 'bad'; className?: string }) {
  const tones = { brand: 'bg-brand', ok: 'bg-ok', warn: 'bg-warn', bad: 'bg-bad' }
  return (
    <div className={cn('h-1.5 w-full overflow-hidden rounded-full bg-elevated', className)}>
      <div className={cn('h-full rounded-full transition-all duration-500', tones[tone])} style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
    </div>
  )
}

export function ScoreRing({ value, size = 46, stroke = 4, tone = 'ok', label }: { value: number; size?: number; stroke?: number; tone?: 'ok' | 'warn' | 'bad' | 'brand'; label?: string }) {
  const r = (size - stroke) / 2
  const c = 2 * Math.PI * r
  const colors = { ok: '#35C981', warn: '#EAB34C', bad: '#EF6675', brand: '#9875F5' }
  const safe = Math.max(0, Math.min(100, value))
  return (
    <div className="relative inline-flex shrink-0 items-center justify-center" style={{ width: size, height: size }} title={label ?? `${value.toFixed(0)} / 100`}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} stroke="#2a2639" strokeWidth={stroke} fill="none" />
        <circle cx={size / 2} cy={size / 2} r={r} stroke={colors[tone]} strokeWidth={stroke} fill="none" strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c - (safe / 100) * c} />
      </svg>
      <span className="absolute text-[11px] font-semibold tabular-nums text-ink">{Math.round(safe)}</span>
    </div>
  )
}

export function Tip({ children, text }: { children: ReactNode; text: string }) {
  return (
    <span title={text} className="cursor-help border-b border-dotted border-mut/70 text-inherit">
      {children}
    </span>
  )
}

export function KeyValue({ label, children, className }: { label: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={cn('flex items-start justify-between gap-3 py-1.5 text-xs', className)}>
      <span className="text-mut">{label}</span>
      <span className="text-right font-medium text-ink">{children}</span>
    </div>
  )
}

export const CHECK_STATUS_META: Record<string, { label: string; tone: BadgeTone; icon: any }> = {
  passed: { label: 'Passed', tone: 'ok', icon: CheckCircle2 },
  failed: { label: 'Failed', tone: 'bad', icon: XCircle },
  warning: { label: 'Warning', tone: 'warn', icon: AlertTriangle },
  not_applicable: { label: 'Not applicable', tone: 'neutral', icon: Info },
}
