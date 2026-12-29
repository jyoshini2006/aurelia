import { AlertTriangle, CheckCircle2, ChevronDown, Info, XCircle } from 'lucide-react'
import { cn, humanize } from '../lib/format'
import type { VerificationCheck } from '../lib/types'
import { Badge } from './ui'

export const CHECK_TONE: Record<string, { icon: any; color: string; bg: string; border: string; badge: 'ok' | 'bad' | 'warn' | 'neutral' }> = {
  passed: { icon: CheckCircle2, color: 'text-ok', bg: 'bg-ok/[0.045]', border: 'border-ok/20', badge: 'ok' },
  failed: { icon: XCircle, color: 'text-bad', bg: 'bg-bad/[0.05]', border: 'border-bad/25', badge: 'bad' },
  warning: { icon: AlertTriangle, color: 'text-warn', bg: 'bg-warn/[0.045]', border: 'border-warn/25', badge: 'warn' },
  not_applicable: { icon: Info, color: 'text-mut', bg: 'bg-surface/50', border: 'border-line', badge: 'neutral' },
}

export function CheckItem({ check, onOpenEvidence, showEvidenceInline = true }: { check: VerificationCheck; onOpenEvidence?: (check: VerificationCheck) => void; showEvidenceInline?: boolean }) {
  const meta = CHECK_TONE[check.status] ?? CHECK_TONE.not_applicable
  const Icon = meta.icon
  return (
    <div className={cn('rounded-xl border', meta.border, meta.bg)}>
      <div className="flex items-start gap-3 p-3.5">
        <Icon className={cn('mt-0.5 h-4 w-4 shrink-0', meta.color)} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-ink">{check.name}</span>
            <Badge tone={meta.badge}>{humanize(check.status)}</Badge>
            <span className="rounded-md border border-line/70 bg-bg/40 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-[0.06em] text-mut">{humanize(check.category)}</span>
          </div>
          {check.reason && <p className="mt-1.5 text-[11.5px] leading-relaxed text-sec">{check.reason}</p>}
          {check.description && <p className="mt-1 text-[11px] leading-relaxed text-mut">{check.description}</p>}
        </div>
        {onOpenEvidence && check.evidence_id && (
          <button onClick={() => onOpenEvidence(check)} className="shrink-0 rounded-lg border border-line bg-elevated px-2.5 py-1 text-[11px] font-medium text-sec transition hover:border-brand/40 hover:text-ink">
            Evidence
          </button>
        )}
      </div>
      {showEvidenceInline && check.evidence && (
        <details className="group border-t border-line/60 px-3.5 py-2">
          <summary className="flex cursor-pointer list-none items-center gap-1.5 text-[11px] font-medium text-mut transition hover:text-sec">
            <ChevronDown className="h-3.5 w-3.5 transition group-open:rotate-180" /> Show evidence record
          </summary>
          <div className="mt-2.5 space-y-2 rounded-lg border border-line/60 bg-bg/40 p-3 text-[11px]">
            <div className="flex flex-wrap gap-x-5 gap-y-1 text-mut">Method: <span className="text-sec">{check.evidence.method ?? '—'}</span>{check.evidence.evidence_id && <span>ID: <span className="font-mono text-mut">{check.evidence.evidence_id}</span></span>}</div>
            <div className="grid gap-2 sm:grid-cols-2">
              <div><div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-mut">Expected</div><pre className="scrollbar-thin max-h-40 overflow-auto whitespace-pre-wrap break-words rounded-md bg-[#0d0c15] p-2 font-mono text-[10.5px] text-[#c7c1d6]">{JSON.stringify(check.evidence.expected, null, 2)}</pre></div>
              <div><div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-mut">Observed</div><pre className="scrollbar-thin max-h-40 overflow-auto whitespace-pre-wrap break-words rounded-md bg-[#0d0c15] p-2 font-mono text-[10.5px] text-[#c7c1d6]">{JSON.stringify(check.evidence.observed, null, 2)}</pre></div>
            </div>
            {check.evidence.tolerance !== null && check.evidence.tolerance !== undefined && (
              <div className="text-mut">Tolerance: <span className="font-mono text-sec">{JSON.stringify(check.evidence.tolerance)}</span></div>
            )}
          </div>
        </details>
      )}
    </div>
  )
}
