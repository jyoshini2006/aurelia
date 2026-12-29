import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle, ArrowRight, BarChart3, CheckCircle2, Clock, Cpu, Database, FileSearch, FlaskConical, Info, Layers, ListChecks,
  LockKeyhole, RefreshCw, ShieldCheck, XCircle,
} from 'lucide-react'
import { api, getErrorMessage } from '../lib/api'
import { cn, formatDateTime, formatNumber, humanize, truncate } from '../lib/format'
import type { Analysis, AnalysisResult, EvidencePayload, VerificationCheck, VerificationReport } from '../lib/types'
import { useAppStore } from '../state/store'
import { CheckItem, CHECK_TONE } from '../components/ChecksList'
import SimpleTable from '../components/SimpleTable'
import TrustBadge from '../components/TrustBadge'
import { Badge, Button, Card, CardHeader, Drawer, EmptyState, ErrorBlock, LoadingBlock, ProgressBar, Segmented, Skeleton } from '../components/ui'

const VERIFIABLE_STATUSES = ['completed', 'completed_with_warning', 'failed']

export default function VerifyPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { activeAnalysisId, setActiveAnalysisId } = useAppStore()
  const [statusFilter, setStatusFilter] = useState<'all' | 'issues' | 'passed'>('all')
  const [categoryFilter, setCategoryFilter] = useState<string>('all')
  const [evidenceCheck, setEvidenceCheck] = useState<VerificationCheck | null>(null)
  const [drawerOpen, setDrawerOpen] = useState(false)

  const analysesQuery = useQuery({ queryKey: ['analyses', 'list', 50], queryFn: () => api.listAnalyses(50) })
  const allAnalyses = analysesQuery.data?.items ?? []
  const selectable = useMemo(() => allAnalyses.filter((a) => VERIFIABLE_STATUSES.includes(a.status) || a.trust_label), [allAnalyses])

  const analysisQuery = useQuery({
    queryKey: ['analysis', activeAnalysisId],
    queryFn: () => api.getAnalysis(activeAnalysisId!),
    enabled: !!activeAnalysisId,
  })
  const analysis: Analysis | null = analysisQuery.data ?? null
  const status = analysis?.status ?? null
  const resultReady = !!activeAnalysisId && (status === 'completed' || status === 'completed_with_warning')

  // Pick the newest verifiable analysis when the workspace is opened without a selection.
  useEffect(() => {
    if (activeAnalysisId) return
    if (selectable.length > 0) setActiveAnalysisId(selectable[0].analysis_id)
  }, [selectable, activeAnalysisId, setActiveAnalysisId])

  // Reset filters and drawer when switching analyses.
  useEffect(() => { setStatusFilter('all'); setCategoryFilter('all'); setEvidenceCheck(null); setDrawerOpen(false) }, [activeAnalysisId])

  const resultQuery = useQuery({
    queryKey: ['analysis', activeAnalysisId, 'result'],
    queryFn: () => api.result(activeAnalysisId!),
    enabled: resultReady,
    staleTime: Infinity,
  })
  const terminal = !!status && VERIFIABLE_STATUSES.includes(status)
  const reportQuery = useQuery({
    queryKey: ['analysis', activeAnalysisId, 'verification'],
    queryFn: () => api.verification(activeAnalysisId!),
    enabled: !!activeAnalysisId && terminal && !resultQuery.data,
    retry: false,
  })
  const evidenceQuery = useQuery({
    queryKey: ['analysis', activeAnalysisId, 'evidence'],
    queryFn: () => api.evidence(activeAnalysisId!),
    enabled: !!activeAnalysisId && terminal && (reportQuery.data !== undefined || resultQuery.data !== undefined),
    retry: false,
  })

  const result: AnalysisResult | null = resultQuery.data ?? null
  const report: VerificationReport | null = result?.verification ?? reportQuery.data ?? null
  const evidenceItems: EvidencePayload[] = (evidenceQuery.data?.items ?? []) as EvidencePayload[]

  const checks: VerificationCheck[] = useMemo(() => {
    if (!report) return []
    return (report.checks ?? []).map((c) => {
      if (c.evidence) return c
      const found = evidenceItems.find((e: any) => (e.evidence_id && e.evidence_id === c.evidence_id) || ((e as any).check_id && (e as any).check_id === c.check_id))
      return found ? { ...c, evidence: found } : c
    })
  }, [report, evidenceItems])

  const openEvidence = (check: VerificationCheck) => { setEvidenceCheck(check); setDrawerOpen(true) }

  if (analysesQuery.isLoading) return <VerifySkeleton />
  if (analysesQuery.isError) return <ErrorBlock title="Verification workspace is unavailable" message={getErrorMessage(analysesQuery.error)} onRetry={() => analysesQuery.refetch()} />

  if (selectable.length === 0) {
    return (
      <EmptyState
        icon={<ShieldCheck className="h-5 w-5" />}
        title="Nothing to verify yet"
        message="Run an analysis in Ask AURELIA first. Once approved and executed, its independent checks, evidence records and trust decision appear here."
        action={<Button onClick={() => navigate('/ask')}>Go to Ask <ArrowRight className="h-4 w-4" /></Button>}
        className="min-h-[420px]"
      />
    )
  }

  const currentInList = activeAnalysisId && selectable.some((a) => a.analysis_id === activeAnalysisId)
  const grouped = groupChecks(checks, statusFilter, categoryFilter)
  const categories = Array.from(new Set(checks.map((c) => c.category)))
  const issues = checks.filter((c) => c.status === 'failed' || c.status === 'warning').length

  return (
    <div className="space-y-5">
      {/* Selector bar */}
      <div className="flex flex-col gap-3 rounded-xl border border-line bg-surface/80 p-3.5 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex min-w-0 flex-1 items-center gap-2.5">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-brandm/60 text-[#cdbdff]"><FileSearch className="h-4 w-4" /></span>
          <div className="min-w-0 flex-1">
            <label htmlFor="verify-analysis" className="block text-[10px] font-semibold uppercase tracking-[0.1em] text-mut">Analysis under review</label>
            <select
              id="verify-analysis" value={activeAnalysisId ?? ''} onChange={(e) => setActiveAnalysisId(e.target.value)}
              className="mt-0.5 h-7 w-full max-w-full cursor-pointer truncate rounded-md border-0 bg-transparent px-0 text-[13px] font-medium text-ink outline-none sm:max-w-[640px]"
            >
              {!currentInList && activeAnalysisId && <option value={activeAnalysisId} className="bg-elevated">Current analysis</option>}
              {selectable.map((a) => (
                <option key={a.analysis_id} value={a.analysis_id} className="bg-elevated">
                  {truncate(a.question, 74)} — {a.trust_label ? humanize(a.trust_label) : humanize(a.status)} · {formatDateTime(a.created_at)}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {report && <TrustBadge label={report.trust_label} />}
          <Button variant="secondary" size="sm" onClick={() => navigate('/ask')}><ListChecks className="h-3.5 w-3.5" /> Open in Ask</Button>
          <Button variant="ghost" size="sm" onClick={() => { queryClient.invalidateQueries({ queryKey: ['analysis', activeAnalysisId] }); queryClient.invalidateQueries({ queryKey: ['analyses', 'list'] }) }} title="Refresh verification data"><RefreshCw className={cn('h-3.5 w-3.5', (analysisQuery.isFetching || reportQuery.isFetching) && 'animate-spin')} /> Refresh</Button>
        </div>
      </div>

      {!activeAnalysisId && <LoadingBlock label="Selecting the latest analysis…" />}
      {activeAnalysisId && analysisQuery.isLoading && <LoadingBlock label="Loading analysis and verification report…" />}
      {analysisQuery.isError && <ErrorBlock title="Could not load this analysis" message={getErrorMessage(analysisQuery.error)} onRetry={() => analysisQuery.refetch()} />}

      {analysis && !terminal && (
        <EmptyState
          icon={<Clock className="h-5 w-5" />}
          title="This analysis has not been executed yet"
          message={`Current status: ${humanize(analysis.status)}. Verification exists only after an approved plan runs and produces a report.`}
          action={<Button onClick={() => navigate('/ask')}>Review plan in Ask <ArrowRight className="h-4 w-4" /></Button>}
        />
      )}

      {analysis && terminal && (resultQuery.isLoading || reportQuery.isLoading) && !report && <LoadingBlock label="Running independent checks…" className="min-h-[300px]" />}
      {analysis && terminal && !report && !resultQuery.isLoading && !reportQuery.isLoading && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1fr)_320px]">
          <Card>
            <div className="flex flex-col items-start gap-3 p-5">
              <TrustBadge label={analysis.trust_label ?? 'cannot_answer'} size="lg" />
              <h2 className="text-lg font-semibold tracking-[-0.02em] text-ink">No verification report was created</h2>
              <p className="text-[13px] leading-relaxed text-sec">{analysis.error || 'This analysis stopped before execution, so there is nothing to recompute. No numbers were guessed.'}</p>
              <div className="rounded-lg border border-line bg-bg/35 px-3.5 py-2.5 text-[11.5px] leading-relaxed text-mut">Question: “{analysis.question}”</div>
              <Button variant="secondary" size="sm" onClick={() => navigate('/ask')}>Ask a new question</Button>
            </div>
          </Card>
          <TrustPolicyCard />
        </div>
      )}

      {report && (
        <>
          {/* Verdict banner */}
          <Card className={cn('relative overflow-hidden', report.trust_label === 'verified' ? 'border-ok/25' : report.trust_label === 'warning' ? 'border-warn/25' : 'border-bad/25')}>
            <div className={cn('absolute inset-x-0 top-0 h-[2px]', report.trust_label === 'verified' ? 'bg-gradient-to-r from-transparent via-ok/80 to-transparent' : report.trust_label === 'warning' ? 'bg-gradient-to-r from-transparent via-warn/80 to-transparent' : 'bg-gradient-to-r from-transparent via-bad/80 to-transparent')} />
            <div className="grid grid-cols-1 gap-5 p-5 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-center">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <TrustBadge label={report.trust_label} size="lg" />
                  <Badge tone="neutral" className="capitalize">{humanize(analysis?.intent)}</Badge>
                  <span className="text-[10.5px] text-mut">Policy {report.policy_version}</span>
                </div>
                <h2 className="mt-3 text-[19px] font-semibold leading-snug tracking-[-0.02em] text-ink">{result?.question || analysis?.question}</h2>
                <p className="mt-1.5 max-w-3xl text-[12.5px] leading-relaxed text-sec">{report.explanation || result?.explanation?.trust_explanation || 'The trust label follows from the checks below.'}</p>
              </div>
              <div className="flex flex-wrap items-center gap-2 lg:justify-end">
                <Button variant="secondary" size="sm" onClick={() => { setEvidenceCheck(checks.find((c) => c.evidence) ?? checks[0] ?? null); setDrawerOpen(true) }}><Layers className="h-3.5 w-3.5" /> Evidence drawer</Button>
                {result && <Button variant="ghost" size="sm" onClick={() => { navigator.clipboard.writeText(result.summary).catch(() => undefined) }}>Copy summary</Button>}
              </div>
            </div>
            <div className="grid grid-cols-2 gap-px border-t border-line bg-line sm:grid-cols-4">
              <VerdictStat label="Checks passed" value={`${report.summary.passed} / ${report.summary.total_checks}`} tone="ok" />
              <VerdictStat label="Warnings" value={String(checks.filter((c) => c.status === 'warning').length)} tone="warn" />
              <VerdictStat label="Failed checks" value={String(report.summary.failed)} tone={report.summary.failed > 0 ? 'bad' : 'neutral'} />
              <VerdictStat label="Not applicable" value={String(report.summary.not_applicable)} tone="neutral" />
            </div>
          </Card>

          <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_320px]">
            <div className="min-w-0 space-y-5">
              {/* Dual-method comparison */}
              <DualMethodCard report={report} checks={checks} result={result} />

              {/* Checks */}
              <Card>
                <CardHeader
                  title="Verification checks" subtitle={`${checks.length} checks · grouped by category · click Evidence on any check to inspect its record`}
                  icon={<ShieldCheck className="h-4 w-4" />}
                  action={<Segmented size="sm" value={statusFilter} onChange={setStatusFilter} options={[{ value: 'all', label: 'All', count: checks.length }, { value: 'issues', label: 'Issues', count: issues }, { value: 'passed', label: 'Passed', count: checks.filter((c) => c.status === 'passed').length }]} />}
                />
                <div className="scrollbar-thin flex gap-1.5 overflow-x-auto border-y border-line/70 px-4 py-2.5">
                  <button onClick={() => setCategoryFilter('all')} className={cn('shrink-0 rounded-lg border px-2.5 py-1 text-[10.5px] font-medium transition', categoryFilter === 'all' ? 'border-brand/35 bg-brand/10 text-[#d7caff]' : 'border-line/70 bg-bg/25 text-sec hover:text-ink')}>All categories</button>
                  {categories.map((cat) => (
                    <button key={cat} onClick={() => setCategoryFilter(cat)} className={cn('shrink-0 rounded-lg border px-2.5 py-1 text-[10.5px] font-medium transition', categoryFilter === cat ? 'border-brand/35 bg-brand/10 text-[#d7caff]' : 'border-line/70 bg-bg/25 text-sec hover:text-ink')}>{humanize(cat)}</button>
                  ))}
                </div>
                <div className="space-y-5 p-4">
                  {grouped.length === 0 ? <EmptyState title="No checks match this filter" message="Switch the filter to All to see every verification check." /> : grouped.map(([category, list]) => (
                    <section key={category}>
                      <div className="mb-2 flex items-center gap-2">
                        <h4 className="text-[11px] font-semibold uppercase tracking-[0.1em] text-sec">{humanize(category)}</h4>
                        <span className="rounded-full border border-line bg-bg/40 px-1.5 text-[10px] text-mut">{list.length}</span>
                        <span className="h-px flex-1 bg-line/60" />
                      </div>
                      <div className="space-y-2">{list.map((check) => <CheckItem key={check.check_id} check={check} onOpenEvidence={openEvidence} showEvidenceInline={false} />)}</div>
                    </section>
                  ))}
                </div>
              </Card>
            </div>

            <div className="space-y-5">
              <TrustPolicyCard />
              <Card>
                <CardHeader title="Report metadata" icon={<FileSearch className="h-4 w-4" />} />
                <div className="space-y-1 px-5 pb-5 text-[11px]">
                  <MetaRow label="Verification ID" value={report.verification_id} mono />
                  <MetaRow label="Execution ID" value={report.execution_id || result?.execution.execution_id} mono />
                  <MetaRow label="Analysis ID" value={report.analysis_id} mono />
                  <MetaRow label="Report engine" value={report.engine || 'Deterministic verification engine'} />
                  <MetaRow label="Policy version" value={report.policy_version} />
                  {result && <MetaRow label="Worker duration" value={`${formatNumber(result.execution.duration_ms / 1000, 3)} s`} />}
                  <MetaRow label="Created" value={report.created_at ? formatDateTime(report.created_at) : '—'} />
                  <MetaRow label="Dataset version" value={result?.artifacts?.[0] ? 'Recorded in evidence' : result ? 'Recorded in evidence' : 'See evidence drawer'} />
                </div>
              </Card>
              {report.limitations?.length > 0 && (
                <Card>
                  <CardHeader title="What verification does not cover" icon={<Info className="h-4 w-4" />} />
                  <ul className="list-disc space-y-1.5 px-8 pb-5 text-[11.5px] leading-relaxed text-sec marker:text-mut/70">{report.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>
                </Card>
              )}
              <Card>
                <CardHeader title="Evidence records" subtitle={`${evidenceItems.length || checks.filter((c) => c.evidence).length} stored record(s)`} icon={<Layers className="h-4 w-4" />} action={<Button variant="ghost" size="sm" className="-mr-2 text-brand" onClick={() => { setEvidenceCheck(checks.find((c) => c.evidence) ?? null); setDrawerOpen(true) }}>Open</Button>} />
                <div className="space-y-1.5 px-4 pb-4">
                  {(evidenceItems.length > 0 ? evidenceItems : checks.filter((c) => c.evidence).map((c) => c.evidence)).slice(0, 6).map((ev: any, i) => (
                    <button key={ev.evidence_id ?? i} onClick={() => { const chk = checks.find((c) => c.evidence_id === ev.evidence_id || c.check_id === ev.check_id); if (chk) openEvidence(chk); else { setEvidenceCheck({ ...(chk ?? {}), evidence: ev, name: humanize(ev.category || 'Evidence') } as VerificationCheck); setDrawerOpen(true) } }} className="flex w-full items-start gap-2.5 rounded-lg border border-line/70 bg-bg/25 px-3 py-2 text-left transition hover:border-brand/35 hover:bg-elevated/60">
                      <span className={cn('mt-1 h-1.5 w-1.5 shrink-0 rounded-full', ev.status === 'passed' ? 'bg-ok' : ev.status === 'failed' ? 'bg-bad' : 'bg-sec')} />
                      <span className="min-w-0 flex-1"><span className="block truncate text-[11px] font-medium text-ink">{ev.method || humanize(ev.category || 'Evidence')}</span><span className="mt-0.5 block truncate font-mono text-[10px] text-mut">{ev.evidence_id}</span></span>
                    </button>
                  ))}
                  {(evidenceItems.length === 0 && checks.filter((c) => c.evidence).length === 0) && <div className="px-1 py-2 text-[11px] text-mut">No evidence records available.</div>}
                </div>
              </Card>
            </div>
          </div>
        </>
      )}

      <EvidenceDrawer
        open={drawerOpen} onOpenChange={setDrawerOpen} check={evidenceCheck} report={report} result={result}
        onPrevNext={(dir) => {
          const idx = checks.findIndex((c) => c.check_id === evidenceCheck?.check_id)
          const next = checks[(idx + dir + checks.length) % checks.length]
          if (next) setEvidenceCheck(next)
        }}
        hasMany={checks.length > 1}
      />
    </div>
  )
}

/* --------------------------------- Helpers --------------------------------- */

function groupChecks(checks: VerificationCheck[], statusFilter: 'all' | 'issues' | 'passed', categoryFilter: string): [string, VerificationCheck[]][] {
  const filtered = checks.filter((c) => {
    if (categoryFilter !== 'all' && c.category !== categoryFilter) return false
    if (statusFilter === 'issues' && !(c.status === 'failed' || c.status === 'warning')) return false
    if (statusFilter === 'passed' && c.status !== 'passed') return false
    return true
  })
  const map = new Map<string, VerificationCheck[]>()
  filtered.forEach((c) => { map.set(c.category, [...(map.get(c.category) ?? []), c]) })
  return Array.from(map.entries())
}

function VerdictStat({ label, value, tone }: { label: string; value: string; tone: 'ok' | 'warn' | 'bad' | 'neutral' }) {
  const colors = { ok: 'text-ok', warn: 'text-warn', bad: 'text-bad', neutral: 'text-ink' }
  return (
    <div className="bg-surface px-4 py-3">
      <div className="text-[10px] font-semibold uppercase tracking-[0.09em] text-mut">{label}</div>
      <div className={cn('mt-1 text-lg font-semibold tabular', colors[tone])}>{value}</div>
    </div>
  )
}

function MetaRow({ label, value, mono }: { label: string; value?: string | null; mono?: boolean }) {
  return (
    <div className="flex items-start justify-between gap-3 border-b border-line/50 py-1.5 last:border-0">
      <span className="shrink-0 text-mut">{label}</span>
      <span className={cn('min-w-0 break-all text-right text-sec', mono && 'font-mono text-[10.5px]')}>{value || '—'}</span>
    </div>
  )
}

function TrustPolicyCard() {
  return (
    <Card>
      <CardHeader title="How trust is decided" subtitle="Deterministic policy applied by the backend" icon={<LockKeyhole className="h-4 w-4" />} />
      <div className="space-y-2 px-5 pb-5">
        {[
          { label: 'Verified', key: 'verified', text: 'Every required check passes. The worker answer agrees with independent recomputation, invariants hold, and no assumption, sensitivity or input warning applies.' },
          { label: 'Warning', key: 'warning', text: 'No critical check failed, but at least one assumption, sensitivity, small-sample, input-quality or forecast caveat applies. Read the qualifier before using the number.' },
          { label: 'Cannot answer', key: 'cannot_answer', text: 'A critical check failed, the method could not be verified, or the question is outside the dataset and supported analyses. No number is offered as fact.' },
        ].map((r) => (
          <div key={r.label} className="rounded-xl border border-line/70 bg-bg/25 p-3">
            <TrustBadge label={r.key} size="sm" />
            <p className="mt-2 text-[11px] leading-relaxed text-sec">{r.text}</p>
          </div>
        ))}
        <p className="pt-1 text-[10.5px] leading-relaxed text-mut">The language model never assigns trust labels. Labels are computed from check statuses stored in the verification engine.</p>
      </div>
    </Card>
  )
}

function friendlyMetric(key: string): string {
  const map: Record<string, string> = { 'group::': 'Group aggregate · ', 'n::': 'Group count · ', 'coef::': 'Coefficient · ', 'r::': 'Correlation · ', 'outliers::': 'Outliers · ', 'cluster::': 'Cluster · ', 'forecast::': 'Forecast · ' }
  for (const [prefix, label] of Object.entries(map)) if (key.startsWith(prefix)) return `${label}${key.slice(prefix.length).replace(/::/g, ' · ')}`
  if (key.startsWith('__')) return humanize(key.replace(/__/g, ''))
  if (key.includes('::')) return `${humanize(key.split('::')[0])} · ${key.split('::').slice(1).join(' · ')}`
  return humanize(key)
}
function cellValue(v: any): string {
  if (typeof v === 'number') return formatNumber(v, 6)
  if (v === null || v === undefined) return '—'
  if (typeof v === 'object') return JSON.stringify(v)
  return String(v)
}

function DualMethodCard({ report, checks, result }: { report: VerificationReport; checks: VerificationCheck[]; result: AnalysisResult | null }) {
  const numericCheck = checks.find((c) => c.category === 'numerical_verification')
  const comparisons: any[] = numericCheck?.evidence?.details?.comparisons ?? numericCheck?.evidence?.details?.recomputed?.comparisons ?? []
  const expected = numericCheck?.evidence?.expected ?? numericCheck?.expected ?? {}
  const observed = numericCheck?.evidence?.observed ?? numericCheck?.observed ?? {}
  const indMethod = numericCheck?.evidence?.method ?? 'Independent recomputation'
  const workerMethod = result?.execution ? `Sandboxed Python worker · ${result.execution.execution_id}` : 'Sandboxed Python worker'

  const rows = comparisons.length > 0 ? comparisons.map((c) => ({ metric: c.metric, key: c.metric, worker: c.primary, independent: c.independent, abs_diff: c.abs_diff, rel_diff: c.rel_diff, ok: c.agrees })) : Array.from(new Set([...Object.keys(expected), ...Object.keys(observed)])).filter((k) => !k.startsWith('__')).map((k) => {
    const p = expected[k]; const i = observed[k]
    const numeric = typeof p === 'number' && typeof i === 'number'
    const ok = numeric ? Math.abs(p - i) <= 1e-6 + 1e-6 * Math.abs(i) : JSON.stringify(p) === JSON.stringify(i)
    return { metric: k, key: k, worker: p, independent: i, abs_diff: numeric ? Math.abs(p - i) : null, rel_diff: numeric && i !== 0 ? Math.abs(p - i) / Math.abs(i) : null, ok }
  })

  return (
    <Card>
      <CardHeader
        title="Two methods, one answer" subtitle="The worker computes the result; an independent path recomputes it from the raw CSV and compares within tolerance."
        icon={<FlaskConical className="h-4 w-4" />}
        action={numericCheck ? <Badge tone={CHECK_TONE[numericCheck.status]?.badge ?? 'neutral'} dot>{humanize(numericCheck.status)}</Badge> : undefined}
      />
      <div className="px-4 pb-4">
        <div className="grid gap-2.5 sm:grid-cols-2">
          <div className="rounded-xl border border-line bg-bg/30 p-3.5">
            <div className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.09em] text-mut"><span className="grid h-6 w-6 place-items-center rounded-md bg-brand/10 text-brand"><Cpu className="h-3.5 w-3.5" /></span> Method A · Worker</div>
            <div className="mt-2 text-xs font-medium text-ink">Primary computation</div>
            <div className="mt-1 break-all font-mono text-[10px] leading-relaxed text-mut">{workerMethod}</div>
            <div className="mt-2.5 flex flex-wrap gap-1.5"><Badge tone="neutral">{result?.execution ? `${formatNumber(result.execution.duration_ms / 1000, 2)} s` : 'sandboxed'}</Badge><Badge tone="neutral">Python / Pandas</Badge></div>
          </div>
          <div className={cn('rounded-xl border p-3.5', numericCheck?.status === 'failed' ? 'border-bad/25 bg-bad/[0.04]' : 'border-line bg-bg/30')}>
            <div className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.09em] text-mut"><span className="grid h-6 w-6 place-items-center rounded-md bg-info/10 text-info"><Database className="h-3.5 w-3.5" /></span> Method B · Independent</div>
            <div className="mt-2 break-words text-xs font-medium text-ink">{indMethod}</div>
            <div className="mt-1 text-[10.5px] leading-relaxed text-mut">{numericCheck?.reason || 'Recomputed from the version CSV with an independent implementation.'}</div>
            <div className="mt-2.5 flex flex-wrap gap-1.5"><Badge tone="neutral">{rows.length} compared value{rows.length === 1 ? '' : 's'}</Badge>{numericCheck?.evidence?.tolerance?.rule && <Badge tone="neutral">Tolerance applied</Badge>}</div>
          </div>
        </div>

        {rows.length > 0 ? (
          <div className="mt-3">
            <SimpleTable
              maxHeight={280}
              rows={rows}
              rowKey={(r) => r.key}
              columns={[
                { key: 'metric', label: 'Value', render: (r) => <span className="text-[11.5px] font-medium text-ink" title={r.key}>{friendlyMetric(r.key)}</span> },
                { key: 'worker', label: 'Worker (A)', align: 'right', render: (r) => <span className="tabular">{cellValue(r.worker)}</span> },
                { key: 'independent', label: 'Independent (B)', align: 'right', render: (r) => <span className="tabular">{cellValue(r.independent)}</span> },
                { key: 'abs_diff', label: 'Abs. diff', align: 'right', render: (r) => <span className="tabular text-mut">{r.abs_diff == null ? '—' : formatNumber(r.abs_diff, 8)}</span> },
                { key: 'rel_diff', label: 'Rel. diff', align: 'right', render: (r) => <span className="tabular text-mut">{r.rel_diff == null ? '—' : r.rel_diff < 0.0001 ? r.rel_diff.toExponential(2) : `${formatNumber(r.rel_diff * 100, 4)}%`}</span> },
                { key: 'ok', label: 'Agrees', align: 'center', render: (r) => r.ok ? <CheckCircle2 className="mx-auto h-3.5 w-3.5 text-ok" /> : <XCircle className="mx-auto h-3.5 w-3.5 text-bad" /> },
              ]}
            />
            <p className="mt-2 flex items-start gap-1.5 text-[10.5px] leading-relaxed text-mut"><Info className="mt-0.5 h-3 w-3 shrink-0" /> Values are compared with an absolute-plus-relative tolerance. A tiny relative difference (for example, floating-point rounding) still counts as agreement when it is inside tolerance.</p>
          </div>
        ) : (
          <div className="mt-3 flex items-start gap-2 rounded-lg border border-line/70 bg-bg/30 px-3 py-2.5 text-[11.5px] leading-relaxed text-sec"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand" /> {numericCheck ? numericCheck.reason : 'This report contains no side-by-side numeric recomputation record. Review the checks below for the verification path that was used.'}</div>
        )}
        <div className="mt-3 flex flex-wrap gap-2 border-t border-line/70 pt-3">
          {checks.filter((c) => c.status === 'passed').slice(0, 5).map((c) => <span key={c.check_id} className="inline-flex items-center gap-1 rounded-full border border-ok/20 bg-ok/[0.045] px-2 py-0.5 text-[10px] text-ok/90"><CheckCircle2 className="h-2.5 w-2.5" /> {c.name}</span>)}
          {checks.filter((c) => c.status === 'failed' || c.status === 'warning').slice(0, 4).map((c) => <span key={c.check_id} className={cn('inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px]', c.status === 'failed' ? 'border-bad/25 bg-bad/[0.05] text-bad' : 'border-warn/25 bg-warn/[0.05] text-warn')}><AlertTriangle className="h-2.5 w-2.5" /> {c.name}</span>)}
        </div>
      </div>
    </Card>
  )
}

/* --------------------------------- Evidence drawer --------------------------------- */

function cleanEvidence(evidence: EvidencePayload): any {
  const copy = JSON.parse(JSON.stringify(evidence))
  if (copy.input_refs?.source && typeof copy.input_refs.source === 'string') {
    copy.input_refs.source = copy.input_refs.source.split('/').slice(-2).join('/')
  }
  return copy
}

function EvidenceDrawer({ open, onOpenChange, check, report, result, onPrevNext, hasMany }: { open: boolean; onOpenChange: (v: boolean) => void; check: VerificationCheck | null; report: VerificationReport | null; result: AnalysisResult | null; onPrevNext: (dir: 1 | -1) => void; hasMany: boolean }) {
  const ev = check?.evidence ? cleanEvidence(check.evidence) : null
  const status = check?.status ?? 'not_applicable'
  const meta = CHECK_TONE[status] ?? CHECK_TONE.not_applicable
  const Icon = meta.icon
  const [tab, setTab] = useState<'structured' | 'json'>('structured')
  useEffect(() => { setTab('structured') }, [check?.check_id])

  return (
    <Drawer
      open={open} onOpenChange={onOpenChange} width="max-w-2xl"
      title={<span className="flex items-center gap-2"><Layers className="h-4 w-4 text-brand" /> Evidence record</span>}
      description={check ? `${check.name} · ${humanize(check.category)}` : 'Select a check to inspect its evidence'}
      footer={check && (
        <>
          {hasMany && <Button variant="ghost" size="sm" onClick={() => onPrevNext(-1)}>← Previous check</Button>}
          {hasMany && <Button variant="ghost" size="sm" onClick={() => onPrevNext(1)}>Next check →</Button>}
          <span className="flex-1" />
          <Button variant="secondary" size="sm" onClick={() => onOpenChange(false)}>Close</Button>
        </>
      )}
    >
      {!check ? <LoadingBlock label="No evidence selected" /> : (
        <div className="space-y-4">
          <div className={cn('rounded-xl border p-4', meta.border, meta.bg)}>
            <div className="flex flex-wrap items-center gap-2">
              <Icon className={cn('h-4 w-4', meta.color)} />
              <span className="text-sm font-semibold text-ink">{check.name}</span>
              <Badge tone={meta.badge}>{humanize(status)}</Badge>
              <span className="rounded-md border border-line/70 bg-bg/40 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-[0.06em] text-mut">{humanize(check.category)}</span>
            </div>
            {check.reason && <p className="mt-2 text-[12px] leading-relaxed text-sec">{check.reason}</p>}
            {ev && <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[10.5px] text-mut"><span className="inline-flex items-center gap-1"><Cpu className="h-3 w-3" /> {ev.method}</span><span className="font-mono">{ev.evidence_id}</span>{ev.timestamp && <span>{formatDateTime(ev.timestamp)}</span>}</div>}
          </div>

          {!ev ? (
            <EmptyState icon={<FileSearch className="h-5 w-5" />} title="No evidence payload stored" message="This check recorded a status and reason but no separate evidence record. Nothing is reconstructed or invented here." />
          ) : (
            <>
              <div className="flex items-center justify-between">
                <h4 className="text-[11px] font-semibold uppercase tracking-[0.1em] text-mut">Evidence payload</h4>
                <Segmented size="sm" value={tab} onChange={setTab} options={[{ value: 'structured', label: 'Structured' }, { value: 'json', label: 'Raw JSON' }]} />
              </div>

              {tab === 'structured' ? (
                <div className="space-y-3">
                  {ev.input_refs && Object.keys(ev.input_refs).length > 0 && (
                    <section className="rounded-xl border border-line bg-surface p-3.5">
                      <h5 className="mb-2 text-[10px] font-semibold uppercase tracking-[0.08em] text-mut">Input references</h5>
                      <div className="space-y-1">{Object.entries(ev.input_refs).map(([k, v]) => <div key={k} className="flex items-start justify-between gap-3 text-[11px]"><span className="text-mut">{humanize(k)}</span><span className="break-all text-right font-mono text-[10.5px] text-sec">{typeof v === 'object' ? JSON.stringify(v) : String(v)}</span></div>)}</div>
                    </section>
                  )}
                  <div className="grid gap-3 sm:grid-cols-2">
                    <section className="min-w-0 rounded-xl border border-line bg-surface p-3.5">
                      <h5 className="mb-2 flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-mut"><span className="h-1.5 w-1.5 rounded-full bg-brand" /> Expected / worker</h5>
                      <pre className="scrollbar-thin max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-[#0d0c15] p-3 font-mono text-[10.5px] leading-relaxed text-[#c7c1d6]">{typeof ev.expected === 'string' ? ev.expected : JSON.stringify(ev.expected, null, 2)}</pre>
                    </section>
                    <section className="min-w-0 rounded-xl border border-line bg-surface p-3.5">
                      <h5 className="mb-2 flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-mut"><span className="h-1.5 w-1.5 rounded-full bg-info" /> Observed / independent</h5>
                      <pre className="scrollbar-thin max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-[#0d0c15] p-3 font-mono text-[10.5px] leading-relaxed text-[#c7c1d6]">{typeof ev.observed === 'string' ? ev.observed : JSON.stringify(ev.observed, null, 2)}</pre>
                    </section>
                  </div>
                  {ev.tolerance !== null && ev.tolerance !== undefined && (
                    <section className="rounded-xl border border-line bg-surface p-3.5">
                      <h5 className="mb-1.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-mut">Tolerance</h5>
                      <pre className="whitespace-pre-wrap break-words font-mono text-[10.5px] leading-relaxed text-sec">{typeof ev.tolerance === 'string' ? ev.tolerance : JSON.stringify(ev.tolerance, null, 2)}</pre>
                    </section>
                  )}
                  {ev.details && Object.keys(ev.details).length > 0 && (
                    <section className="rounded-xl border border-line bg-surface p-3.5">
                      <h5 className="mb-2 text-[10px] font-semibold uppercase tracking-[0.08em] text-mut">Method details</h5>
                      <pre className="scrollbar-thin max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-[#0d0c15] p-3 font-mono text-[10.5px] leading-relaxed text-[#c7c1d6]">{JSON.stringify(ev.details, null, 2)}</pre>
                    </section>
                  )}
                </div>
              ) : (
                <pre className="scrollbar-thin max-h-[62vh] overflow-auto whitespace-pre-wrap break-words rounded-xl border border-line bg-[#0d0c15] p-4 font-mono text-[10.5px] leading-relaxed text-[#c7c1d6]">{JSON.stringify({ check: { check_id: check.check_id, name: check.name, category: check.category, status: check.status, reason: check.reason }, evidence: ev }, null, 2)}</pre>
              )}
              <p className="flex items-start gap-2 rounded-xl border border-line/70 bg-bg/30 p-3 text-[10.5px] leading-relaxed text-mut"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0" /> Evidence is stored when verification runs and is read-only afterwards. It records what was compared, the method, tolerance and outcome — independent of the language model.</p>
            </>
          )}
        </div>
      )}
    </Drawer>
  )
}

function VerifySkeleton() {
  return (
    <div className="space-y-5">
      <Skeleton className="h-[70px] w-full" />
      <Skeleton className="h-[170px] w-full" />
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_320px]">
        <Skeleton className="h-[420px] w-full" />
        <Skeleton className="h-[320px] w-full" />
      </div>
    </div>
  )
}
