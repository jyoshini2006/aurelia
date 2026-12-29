import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export function formatNumber(value: unknown, digits = 2): string {
  if (value === null || value === undefined || value === '') return '—'
  const n = typeof value === 'number' ? value : Number(value)
  if (!Number.isFinite(n)) return String(value)
  const abs = Math.abs(n)
  if (abs !== 0 && (abs >= 1e7 || abs < 0.001)) return n.toExponential(3)
  return new Intl.NumberFormat('en-US', { maximumFractionDigits: digits, minimumFractionDigits: 0 }).format(n)
}

export function formatPct(value: unknown, digits = 1): string {
  if (value === null || value === undefined || value === '') return '—'
  const n = typeof value === 'number' ? value : Number(value)
  if (!Number.isFinite(n)) return String(value)
  const pct = Math.abs(n) <= 1 ? n * 100 : n
  return `${pct.toFixed(digits)}%`
}

export function formatBytes(bytes: unknown): string {
  const n = Number(bytes)
  if (!Number.isFinite(n) || n <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB']
  const i = Math.min(units.length - 1, Math.floor(Math.log(n) / Math.log(1024)))
  return `${(n / 1024 ** i).toFixed(i === 0 ? 0 : 1)} ${units[i]}`
}

export function timeAgo(iso?: string | null): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  const diff = Date.now() - date.getTime()
  const mins = Math.floor(diff / 60000)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins}m ago`
  const hrs = Math.floor(mins / 60)
  if (hrs < 24) return `${hrs}h ago`
  const days = Math.floor(hrs / 24)
  if (days < 30) return `${days}d ago`
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

export function formatDateTime(iso?: string | null): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

export function humanize(value?: string | null): string {
  if (!value) return '—'
  return value.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

export function titleCase(value?: string | null): string {
  if (!value) return '—'
  return value.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase())
}

export function truncate(value: string, max = 80): string {
  return value.length > max ? `${value.slice(0, max - 1)}…` : value
}

export const TRUST_META: Record<string, { label: string; className: string; dot: string; text: string; bg: string; border: string }> = {
  verified: {
    label: 'Verified',
    className: 'text-ok bg-ok/10 border-ok/30',
    dot: 'bg-ok',
    text: 'text-ok',
    bg: 'bg-ok/10',
    border: 'border-ok/30',
  },
  warning: {
    label: 'Warning',
    className: 'text-warn bg-warn/10 border-warn/30',
    dot: 'bg-warn',
    text: 'text-warn',
    bg: 'bg-warn/10',
    border: 'border-warn/30',
  },
  cannot_answer: {
    label: 'Cannot answer',
    className: 'text-bad bg-bad/10 border-bad/30',
    dot: 'bg-bad',
    text: 'text-bad',
    bg: 'bg-bad/10',
    border: 'border-bad/30',
  },
}

export const STATUS_LABELS: Record<string, string> = {
  received: 'Received',
  planning: 'Planning',
  awaiting_clarification: 'Needs clarification',
  awaiting_approval: 'Needs approval',
  approved: 'Approved',
  executing: 'Executing',
  verifying: 'Verifying',
  completed: 'Completed',
  completed_with_warning: 'Completed with qualification',
  failed: 'Failed',
  cancelled: 'Cancelled',
}
