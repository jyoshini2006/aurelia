import { AlertTriangle, ShieldAlert, ShieldCheck } from 'lucide-react'
import { cn, TRUST_META } from '../lib/format'

export default function TrustBadge({ label, size = 'md', className, showIcon = true }: { label?: string | null; size?: 'sm' | 'md' | 'lg'; className?: string; showIcon?: boolean }) {
  if (!label) {
    return (
      <span className={cn('inline-flex items-center gap-1.5 rounded-full border border-line bg-elevated px-2.5 py-0.5 text-[11px] font-medium text-sec', className)}>
        Not verified
      </span>
    )
  }
  const meta = TRUST_META[label] ?? { label: label.replace(/_/g, ' '), className: 'text-sec bg-elevated border-line', dot: 'bg-sec', text: 'text-sec', bg: 'bg-elevated', border: 'border-line' }
  const Icon = label === 'verified' ? ShieldCheck : label === 'warning' ? AlertTriangle : ShieldAlert
  const sizes = {
    sm: 'px-2 py-0.5 text-[10px] gap-1',
    md: 'px-2.5 py-1 text-xs gap-1.5',
    lg: 'px-3.5 py-1.5 text-sm gap-2',
  }
  const iconSizes = { sm: 'h-3 w-3', md: 'h-3.5 w-3.5', lg: 'h-4 w-4' }
  return (
    <span className={cn('inline-flex items-center rounded-full border font-semibold tracking-[0.01em]', meta.className, sizes[size], className)} role="status" aria-label={`Trust status: ${meta.label}`}>
      {showIcon && <Icon className={iconSizes[size]} aria-hidden />}
      {meta.label}
    </span>
  )
}
