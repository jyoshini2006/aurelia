import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Activity, AlertTriangle, ArrowRight, BarChart3, Check, CheckCircle2, ChevronDown, Clock, Code2, Cpu, FlaskConical, Info, Layers,
  MessageSquare, Play, RefreshCw, Search, ShieldCheck, Sparkles, Target, Timer, XCircle,
} from 'lucide-react'
import { api, getErrorMessage } from '../lib/api'
import { cn, formatDateTime, formatNumber, formatPct, humanize, truncate } from '../lib/format'
import type { BenchmarkResultRow, BenchmarkRun, BenchmarkSystemSummary } from '../lib/types'
import { toast } from '../state/store'
import TrustBadge from '../components/TrustBadge'
import SimpleTable from '../components/SimpleTable'
import { Badge, Button, Card, CardHeader, EmptyState, ErrorBlock, LoadingBlock, Modal, ProgressBar, Segmented, Skeleton } from '../components/ui'

const SYSTEM_META: Record<string, { short: string; role: string; icon: any; accent: string; chip: string }> = {
  plain_llm: { short: 'Plain local LM', role: 'Language model only. No dataset access, no calculator, no code execution.', icon: MessageSquare, accent: 'border-line', chip: 'bg-elevated text-sec' },
  llm_with_code: { short: 'Local LM + sandbox execution', role: 'Local model plans, then computes in the sandbox. No independent verification or trust label.', icon: Code2, accent: 'border-info/25', chip: 'bg-info/10 text-info' },
  aurelia: { short: 'Complete AURELIA', role: 'Local model + plan review + sandbox execution + independent verification and a deterministic trust label.', icon: ShieldCheck, accent: 'border-brand/40', chip: 'bg-brand/10 text-[#d7caff]' },
}
const SYSTEM_ORDER = ['plain_llm', 'llm_with_code', 'aurelia']
const FALLBACK_CATEGORIES = [
  { id: 'descriptive', label: 'Descriptive statistics', cases: 1 }, { id: 'aggregation', label: 'Aggregation', cases: 2 },
  { id: 'missing_values', label: 'Missing values', cases: 1 }, { id: 'outlier_detection', label: 'Outlier detection', cases: 1 },
  { id: 'correlation', label: 'Correlation', cases: 1 }, { id: 'hypothesis_testing', label: 'Hypothesis testing', cases: 1 },
  { id: 'regression', label: 'Regression', cases: 1 }, { id: 'clustering', label: 'Clustering', cases: 1 },
  { id: 'forecasting', label: 'Forecasting', cases: 1 }, { id: 'ambiguous', label: 'Ambiguous questions', cases: 1 },
  { id: 'unanswerable', label: 'Unanswerable questions', cases: 1 },
]

function pct(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—'
  return `${(v * 100).toFixed(digits)}%`
}
function ci(obj: { low: number; high: number } | null | undefined): string {
  if (!obj) return '—'
  return `95% CI ${(obj.low * 100).toFixed(1)}% – ${(obj.high * 100).toFixed(1)}%`
}

export default function EvaluatePage() {
  const queryClient = useQueryClient()
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null)
  const [runModalOpen, setRunModalOpen] = useState(false)
  const [filterSystem, setFilterSystem] = useState('all')
  const [filterCategory, setFilterCategory] = useState('all')
  const [filterOutcome, setFilterOutcome] = useState('all')
  const [detailRow, setDetailRow] = useState<BenchmarkResultRow | null>(null)
  const [runStartedAt, setRunStartedAt] = useState<number | null>(null)
  const [elapsed, setElapsed] = useState(0)

  const listQuery = useQuery({ queryKey: ['benchmarks', 'list'], queryFn: () => api.listBenchmarks(1, 20) })
  const runs = listQuery.data?.items ?? []

  useEffect(() => {
    if (selectedRunId || !runs.length) return
    setSelectedRunId(runs[0].benchmark_id)
  }, [runs, selectedRunId])

  useEffect(() => {
    if (!selectedRunId) return
    setFilterSystem('all'); setFilterCategory('all'); setFilterOutcome('all'); setDetailRow(null)
  }, [selectedRunId])

  useEffect(() => {
    if (runStartedAt === null) { setElapsed(0); return }
    const t = window.setInterval(() => setElapsed(Math.floor((Date.now() - (runStartedAt ?? Date.now())) / 1000)), 500)
    return () => window.clearInterval(t)
  }, [runStartedAt])

  const detailQuery = useQuery({
    queryKey: ['benchmark', selectedRunId],
    queryFn: () => api.getBenchmark(selectedRunId!),
    enabled: !!selectedRunId,
  })
  const run: BenchmarkRun | null = detailQuery.data ?? null
  const summary: any = run?.summary && Object.keys(run.summary).length > 0 ? run.summary : null
  const results: BenchmarkResultRow[] = run?.results ?? []
  const systems: string[] = summary?.systems?.map((s: any) => s.id) ?? SYSTEM_ORDER
  const categoryOptions = useMemo<{ id: string; label: string; cases: number }[]>(() => {
    if (!summary?.categories?.length) return FALLBACK_CATEGORIES
    const seen = new Set<string>()
    const unique = summary.categories.filter((c: any) => { if (seen.has(c.id)) return false; seen.add(c.id); return true })
    return unique.map((c: any) => {
      const row = summary.per_category?.find((p: any) => p.category === c.id)
      const cases = row ? (row[systems[0]]?.cases ?? 0) : 0
      return { id: c.id, label: c.label, cases }
    })
  }, [summary, systems])
  const perCategoryRows = useMemo(() => {
    const seen = new Set<string>()
    return ((summary?.per_category ?? []) as any[]).filter((r) => { if (seen.has(r.category)) return false; seen.add(r.category); return true })
  }, [summary])

  const runMutation = useMutation({
    mutationFn: (payload: { benchmark_name?: string; categories?: string[] | null; systems?: string[] | null }) => api.runBenchmark(payload),
    onMutate: () => { setRunStartedAt(Date.now()); setElapsed(0) },
    onSuccess: (newRun) => {
      queryClient.setQueryData(['benchmark', newRun.benchmark_id], newRun)
      queryClient.invalidateQueries({ queryKey: ['benchmarks', 'list'] })
      setSelectedRunId(newRun.benchmark_id)
      setRunModalOpen(false)
      setRunStartedAt(null)
      const s: any = newRun.summary
      const acc = s?.by_system?.aurelia?.accuracy
      toast.success('Benchmark completed', acc !== undefined ? `Full AURELIA accuracy ${(acc * 100).toFixed(1)}% across ${s.by_system.aurelia.total_cases} cases.` : 'Results are stored and ready to inspect.')
    },
    onError: (err) => { setRunStartedAt(null); toast.error('Benchmark failed', getErrorMessage(err)) },
  })

  const filteredResults = useMemo(() => results.filter((r) => {
    if (filterSystem !== 'all' && r.system !== filterSystem) return false
    if (filterCategory !== 'all' && r.category !== filterCategory) return false
    if (filterOutcome === 'incorrect' && r.correct) return false
    if (filterOutcome === 'not_verified' && !(r.correct && r.trust_label !== 'verified')) return false
    if (filterOutcome === 'qualified' && !(r.trust_label === 'warning' || r.trust_label === 'cannot_answer')) return false
    return true
  }), [results, filterSystem, filterCategory, filterOutcome])

  if (listQuery.isLoading) return <EvaluateSkeleton />
  if (listQuery.isError) return <ErrorBlock title="Evaluation lab is unavailable" message={getErrorMessage(listQuery.error)} onRetry={() => listQuery.refetch()} />

  const running = runMutation.isPending

  return (
    <div className="space-y-5">
      {/* Toolbar */}
      <div className="flex flex-col gap-3 rounded-xl border border-line bg-surface/80 p-3.5 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex min-w-0 flex-1 items-center gap-2.5">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-brandm/60 text-[#cdbdff]"><FlaskConical className="h-4 w-4" /></span>
          <div className="min-w-0 flex-1">
            <label htmlFor="benchmark-run" className="block text-[10px] font-semibold uppercase tracking-[0.1em] text-mut">Benchmark run</label>
            {runs.length === 0 ? (
              <div className="mt-0.5 text-[13px] font-medium text-sec">No runs yet</div>
            ) : (
              <select id="benchmark-run" value={selectedRunId ?? ''} onChange={(e) => setSelectedRunId(e.target.value)} className="mt-0.5 h-7 w-full max-w-full cursor-pointer truncate rounded-md border-0 bg-transparent px-0 text-[13px] font-medium text-ink outline-none sm:max-w-[620px]">
                {runs.map((r) => <option key={r.benchmark_id} value={r.benchmark_id} className="bg-elevated">{r.benchmark_name} — {humanize(r.status)} · {formatDateTime(r.created_at)}</option>)}
              </select>
            )}
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {run && <Badge tone={run.status === 'completed' ? 'ok' : run.status === 'failed' ? 'bad' : 'warn'} dot>{humanize(run.status)}</Badge>}
          <Button variant="secondary" size="sm" onClick={() => { listQuery.refetch(); if (selectedRunId) detailQuery.refetch() }} title="Refresh runs"><RefreshCw className={cn('h-3.5 w-3.5', (listQuery.isFetching || detailQuery.isFetching) && 'animate-spin')} /> Refresh</Button>
          <Button size="sm" onClick={() => setRunModalOpen(true)} disabled={running}><Play className="h-3.5 w-3.5" /> Run new benchmark</Button>
        </div>
      </div>

      {running && (
        <Card className="overflow-hidden border-brand/30">
          <div className="flex flex-col gap-3 p-5 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-3">
              <span className="relative grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-brand/10 text-brand"><FlaskConical className="h-5 w-5" /><span className="absolute inset-0 animate-soft-pulse rounded-xl bg-brand/10" /></span>
              <div>
                <div className="text-sm font-semibold text-ink">Benchmark running… <span className="ml-1 font-normal tabular text-brand">{elapsed}s</span></div>
                <p className="mt-1 max-w-2xl text-xs leading-relaxed text-sec">Every case is actually executed for each selected system. AURELIA cases run in isolated workers, so a full 12-case × 3-system run takes about one minute. Keep this tab open — the report appears as soon as it finishes.</p>
              </div>
            </div>
            <div className="flex items-center gap-2 text-[11px] text-mut"><Timer className="h-3.5 w-3.5" /> Measured live · nothing hardcoded</div>
          </div>
          <div className="h-1 w-full overflow-hidden bg-elevated"><div className="h-full w-1/3 animate-[softPulse_1.4s_ease-in-out_infinite] rounded-full bg-gradient-to-r from-brand/40 via-brand to-brand/40" /></div>
        </Card>
      )}

      {runs.length === 0 && !running && (
        <>
          <EmptyState
            icon={<FlaskConical className="h-5 w-5" />}
            title="No benchmark has been run yet"
            message="Run the reproducible benchmark to measure real answer accuracy, verification coverage and trust calibration across three systems. Every value comes from live execution — nothing is pre-filled or hardcoded."
            action={<Button onClick={() => setRunModalOpen(true)}><Play className="h-4 w-4" /> Run the benchmark</Button>}
            className="min-h-[300px]"
          />
          <div className="grid gap-4 md:grid-cols-3">
            {SYSTEM_ORDER.map((id) => {
              const meta = SYSTEM_META[id]
              const Icon = meta.icon
              return (
                <Card key={id} className="p-4">
                  <div className="flex items-center gap-2.5"><span className={cn('grid h-8 w-8 place-items-center rounded-lg', meta.chip)}><Icon className="h-4 w-4" /></span><div className="text-sm font-semibold text-ink">{meta.short}</div></div>
                  <p className="mt-2.5 text-xs leading-relaxed text-sec">{meta.role}</p>
                </Card>
              )
            })}
          </div>
          <Card><div className="flex items-start gap-2.5 p-4 text-xs leading-relaxed text-sec"><Info className="mt-0.5 h-4 w-4 shrink-0 text-brand" /><span><span className="font-medium text-ink">Why three systems?</span> The benchmark isolates what verification adds. The local LM-only baseline refuses to guess numbers; the execution-only baseline can compute answers but cannot certify them. Only AURELIA assigns Verified, Warning or Cannot answer labels using deterministic backend checks. A full run includes 12 cases across 11 categories, including ambiguous and unanswerable questions.</span></div></Card>
        </>
      )}

      {selectedRunId && detailQuery.isLoading && !running && <LoadingBlock label="Loading benchmark results…" className="min-h-[300px]" />}
      {selectedRunId && detailQuery.isError && !running && <ErrorBlock title="Could not load this benchmark run" message={getErrorMessage(detailQuery.error)} onRetry={() => detailQuery.refetch()} />}

      {run && run.status === 'failed' && (
        <ErrorBlock title="This benchmark run failed" message={run.error || 'The run stopped before producing a summary.'} onRetry={() => setRunModalOpen(true)} />
      )}

      {run && run.status === 'completed' && summary && (
        <>
          {/* Run meta + key finding */}
          <Card className="relative overflow-hidden">
            <div className="absolute inset-x-0 top-0 h-[2px] bg-gradient-to-r from-transparent via-brand/70 to-transparent" />
            <div className="grid gap-5 p-5 lg:grid-cols-[minmax(0,1fr)_320px]">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone="brand">{run.benchmark_name}</Badge>
                  <Badge tone="neutral">{summary.by_system?.[systems[0]]?.total_cases ?? '—'} cases</Badge>
                  <Badge tone="neutral">{systems.length} systems</Badge>
                  <Badge tone="neutral">{categoryOptions.filter((c) => c.cases > 0).length} categories</Badge>
                </div>
                <h2 className="mt-3 text-[21px] font-semibold leading-snug tracking-[-0.025em] text-ink">Accuracy is not enough. Trust calibration is the point.</h2>
                <p className="mt-2 max-w-3xl text-[12.5px] leading-relaxed text-sec">{summary.key_finding}</p>
                <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[10.5px] text-mut">
                  <span className="inline-flex items-center gap-1"><Clock className="h-3 w-3" /> Started {formatDateTime(run.created_at)}</span>
                  {run.finished_at && <span>Finished {formatDateTime(run.finished_at)}</span>}
                  <span className="inline-flex items-center gap-1"><Activity className="h-3 w-3" /> {summary.confidence_interval_method?.slice(0, 90) || 'Wilson 95% intervals'}</span>
                </div>
                <details className="group mt-3 rounded-xl border border-line/70 bg-bg/25 px-3.5 py-2.5">
                  <summary className="flex cursor-pointer list-none items-center justify-between text-[11px] font-semibold text-sec"><span>Metric definitions & confidence intervals</span><ChevronDown className="h-3.5 w-3.5 text-mut transition group-open:rotate-180" /></summary>
                  <div className="mt-2 space-y-1.5">{Object.entries(summary.metric_definitions ?? {}).map(([k, v]) => <div key={k} className="text-[11px] leading-relaxed text-sec"><span className="font-medium text-ink">{humanize(k)}.</span> {String(v)}</div>)}</div>
                </details>
              </div>
              <AureliaVerdict summary={summary} />
            </div>
          </Card>

          {/* Three systems */}
          <div className="grid gap-4 lg:grid-cols-3">
            {systems.map((id) => <SystemCard key={id} system={id} data={summary.by_system?.[id]} highlight={id === 'aurelia'} />)}
          </div>

          {/* Ablation + categories */}
          <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,0.95fr)_minmax(0,1.25fr)]">
            <Card>
              <CardHeader title="Ablation: what each layer adds" subtitle="Accuracy vs trust calibration across the three measured configurations" icon={<Layers className="h-4 w-4" />} />
              <div className="space-y-4 px-5 pb-4">
                {(summary.ablation ?? []).map((a: any) => (
                  <div key={a.system} className="rounded-xl border border-line/70 bg-bg/25 p-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2"><span className={cn('h-2 w-2 rounded-full', a.system === 'aurelia' ? 'bg-brand' : a.system === 'llm_with_code' ? 'bg-info' : 'bg-mut')} /><span className="text-xs font-semibold text-ink">{a.name}</span></div>
                      <span className="text-sm font-semibold tabular text-ink">{pct(a.accuracy)}</span>
                    </div>
                    <ProgressBar className="mt-2.5" value={(a.accuracy ?? 0) * 100} tone={a.system === 'aurelia' ? 'brand' : a.system === 'llm_with_code' ? 'brand' : 'warn'} />
                    <div className="mt-2.5 grid grid-cols-3 gap-2 text-[10.5px]">
                      <div><div className="text-mut">False Verified</div><div className={cn('mt-0.5 font-semibold tabular', a.false_verified_rate == null ? 'text-mut' : a.false_verified_rate > 0 ? 'text-bad' : 'text-ok')}>{a.false_verified_rate == null ? 'Undefined' : pct(a.false_verified_rate)}</div></div>
                      <div><div className="text-mut">False rejection</div><div className="mt-0.5 font-semibold tabular text-ink">{a.false_rejection_rate == null ? '—' : pct(a.false_rejection_rate)}</div></div>
                      <div><div className="text-mut">Verified labels</div><div className="mt-0.5 font-semibold tabular text-ink">{a.verified}</div></div>
                    </div>
                  </div>
                ))}
                <p className="flex items-start gap-2 rounded-lg border border-line/70 bg-bg/25 px-3 py-2.5 text-[10.5px] leading-relaxed text-mut"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand" /> {summary.ablation_note}</p>
              </div>
            </Card>

            <Card className="overflow-hidden">
              <CardHeader title="Performance by category" subtitle="Correct answers and Verified labels per system; N/A is an undefined rate, not zero" icon={<Target className="h-4 w-4" />} />
              <div className="px-4 pb-4">
                <SimpleTable
                  maxHeight={440}
                  rows={perCategoryRows}
                  rowKey={(r) => r.category}
                  columns={[
                    { key: 'label', label: 'Category', render: (r) => <span className="whitespace-nowrap text-[11.5px] font-medium text-ink">{r.label}</span> },
                    ...systems.map((sys) => ({
                      key: sys, label: SYSTEM_META[sys]?.short ?? sys, align: 'center' as const,
                      render: (r: any) => {
                        const cell = r[sys]
                        if (!cell || !cell.cases) return <span className="text-mut">—</span>
                        return (
                          <div className="flex flex-col items-center gap-0.5">
                            <span className={cn('inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-semibold tabular', cell.correct === cell.cases ? 'bg-ok/10 text-ok' : cell.correct === 0 ? 'bg-bad/10 text-bad' : 'bg-warn/10 text-warn')}>{cell.correct}/{cell.cases}</span>
                            {sys === 'aurelia' ? <span className="text-[9.5px] text-mut">{cell.verified} verified{cell.incorrect_verified > 0 ? ` · ${cell.incorrect_verified} wrong` : ''}</span> : <span className="text-[9.5px] text-mut">no trust labels</span>}
                          </div>
                        )
                      },
                    })),
                  ]}
                />
              </div>
            </Card>
          </div>

          {/* Cases */}
          <Card className="overflow-hidden">
            <CardHeader
              title="Case-by-case results" subtitle={`${filteredResults.length} of ${results.length} runs shown · click any row for the full question, expected answer and grading detail`} icon={<Search className="h-4 w-4" />}
            />
            <div className="flex flex-col gap-2.5 border-y border-line/70 px-4 py-3 lg:flex-row lg:items-center lg:justify-between">
              <Segmented
                size="sm" value={filterSystem} onChange={setFilterSystem}
                options={[{ value: 'all', label: 'All systems', count: results.length }, ...systems.map((s) => ({ value: s, label: SYSTEM_META[s]?.short ?? s, count: results.filter((r) => r.system === s).length }))]}
              />
              <div className="flex flex-wrap items-center gap-2">
                <select value={filterCategory} onChange={(e) => setFilterCategory(e.target.value)} className="h-8 rounded-lg border border-line bg-surface px-2.5 text-[11px] text-sec" aria-label="Filter by category">
                  <option value="all">All categories</option>
                  {(summary.categories ?? []).map((c: any) => <option key={c.id} value={c.id}>{c.label}</option>)}
                </select>
                <select value={filterOutcome} onChange={(e) => setFilterOutcome(e.target.value)} className="h-8 rounded-lg border border-line bg-surface px-2.5 text-[11px] text-sec" aria-label="Filter by outcome">
                  <option value="all">All outcomes</option>
                  <option value="incorrect">Incorrect answers</option>
                  <option value="not_verified">Correct, not Verified</option>
                  <option value="qualified">Warning or Cannot answer</option>
                </select>
              </div>
            </div>
            <div className="p-4">
              <SimpleTable
                maxHeight={480} rows={filteredResults} rowKey={(r) => r.result_id} onRowClick={(r) => setDetailRow(r as BenchmarkResultRow)}
                emptyMessage="No runs match these filters."
                columns={[
                  { key: 'case_id', label: 'Case', render: (r) => <span className="inline-flex items-center gap-1.5"><span className="rounded-md border border-line bg-bg/40 px-1.5 py-0.5 font-mono text-[10.5px] text-sec">{r.case_id}</span><span className="text-[10px] capitalize text-mut">{humanize(r.category)}</span></span> },
                  { key: 'question', label: 'Question', render: (r) => <span className="block max-w-[185px] truncate text-[11.5px] text-ink" title={r.question}>{r.question}</span> },
                  { key: 'system', label: 'System', render: (r) => <span className={cn('inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[10.5px] font-medium', SYSTEM_META[r.system]?.chip ?? 'bg-elevated text-sec')}>{SYSTEM_META[r.system]?.short ?? (r.details as any)?.system_label ?? r.system}</span> },
                  { key: 'actual', label: 'Actual answer', render: (r) => <span className="block max-w-[185px] truncate text-[11px] text-sec" title={r.actual}>{r.actual ? r.actual.replace(/\s+/g, ' ') : '—'}</span> },
                  { key: 'correct', label: 'Correct', align: 'center', render: (r) => r.correct ? <CheckCircle2 className="mx-auto h-4 w-4 text-ok" /> : <XCircle className="mx-auto h-4 w-4 text-bad" /> },
                  { key: 'trust_label', label: 'Trust', align: 'center', render: (r) => r.trust_label ? <TrustBadge label={r.trust_label} size="sm" /> : <span className="text-[10px] text-mut">Not produced</span> },
                  { key: 'duration_ms', label: 'Time', align: 'right', render: (r) => <span className="tabular text-mut">{formatNumber(r.duration_ms / 1000, 2)} s</span> },
                ]}
              />
            </div>
          </Card>
        </>
      )}

      <RunBenchmarkModal
        open={runModalOpen} onOpenChange={setRunModalOpen} categoryOptions={categoryOptions}
        defaultName={`AURELIA benchmark · ${new Date().toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}`}
        loading={running}
        onRun={(payload) => runMutation.mutate(payload)}
      />
      <CaseDetailModal row={detailRow} onOpenChange={(v) => { if (!v) setDetailRow(null) }} />
    </div>
  )
}

/* --------------------------------- Sub-components --------------------------------- */

function AureliaVerdict({ summary }: { summary: any }) {
  const a: BenchmarkSystemSummary | undefined = summary.by_system?.aurelia
  if (!a) return null
  const fvr = a.false_verified_rate
  return (
    <div className="rounded-xl border border-brand/25 bg-gradient-to-br from-brand/[0.09] to-transparent p-4">
      <div className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.1em] text-mut"><Sparkles className="h-3.5 w-3.5 text-brand" /> AURELIA headline</div>
      <div className="mt-2 grid grid-cols-2 gap-3">
        <div><div className="text-[10px] text-mut">Accuracy</div><div className="mt-0.5 text-[26px] font-semibold leading-none tracking-[-0.03em] text-ink tabular">{pct(a.accuracy)}</div><div className="mt-1 text-[10px] text-mut">{a.correct} of {a.total_cases} correct · {ci(a.accuracy_ci95)}</div></div>
        <div><div className="text-[10px] text-mut">False Verified rate</div><div className={cn('mt-0.5 text-[26px] font-semibold leading-none tracking-[-0.03em] tabular', fvr == null ? 'text-mut' : fvr > 0 ? 'text-bad' : 'text-ok')}>{fvr == null ? 'N/A' : pct(fvr)}</div><div className="mt-1 text-[10px] text-mut">{fvr == null ? 'No Verified labels in this run' : `${a.incorrect_verified} incorrect of ${a.verified_count} Verified · ${ci(a.false_verified_ci95)}`}</div></div>
      </div>
      <div className="mt-3 grid grid-cols-3 gap-2 border-t border-line/70 pt-3 text-[10.5px]">
        <div><div className="text-mut">Verified labels</div><div className="mt-0.5 font-semibold text-ink">{a.verified_count}</div></div>
        <div><div className="text-mut">False rejection</div><div className="mt-0.5 font-semibold text-ink">{a.false_rejection_rate == null ? '—' : pct(a.false_rejection_rate)}</div></div>
        <div><div className="text-mut">Avg latency</div><div className="mt-0.5 font-semibold text-ink">{formatNumber(a.average_latency_ms / 1000, 2)} s</div></div>
      </div>
    </div>
  )
}

function SystemCard({ system, data, highlight }: { system: string; data?: BenchmarkSystemSummary; highlight?: boolean }) {
  const meta = SYSTEM_META[system] ?? { short: data?.label ?? system, role: '', icon: Cpu, accent: 'border-line', chip: 'bg-elevated text-sec' }
  const Icon = meta.icon
  if (!data) return <Card className="p-5"><div className="text-sm text-mut">No results for {meta.short}.</div></Card>
  const fvr = data.false_verified_rate
  return (
    <Card className={cn('relative overflow-hidden', meta.accent)}>
      {highlight && <div className="absolute inset-x-0 top-0 h-[2px] bg-gradient-to-r from-transparent via-brand to-transparent" />}
      <div className="p-5">
        <div className="flex items-start justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <span className={cn('grid h-9 w-9 shrink-0 place-items-center rounded-xl', meta.chip)}><Icon className="h-4 w-4" /></span>
            <div><div className="text-sm font-semibold leading-tight text-ink">{meta.short}</div><div className="mt-0.5 text-[10px] uppercase tracking-[0.08em] text-mut">{highlight ? 'Full system' : system === 'llm_with_code' ? 'Ablation' : 'Baseline'}</div></div>
          </div>
          {highlight && <Badge tone="brand">AURELIA</Badge>}
        </div>
        <p className="mt-3 min-h-[52px] text-[11.5px] leading-relaxed text-sec">{meta.role || data.label}</p>

        <div className="mt-4 flex items-end justify-between gap-3">
          <div><div className="text-[10px] font-semibold uppercase tracking-[0.09em] text-mut">Answer accuracy</div><div className="mt-1 text-[32px] font-semibold leading-none tracking-[-0.03em] text-ink tabular">{pct(data.accuracy)}</div><div className="mt-1.5 text-[10.5px] text-mut">{data.correct} / {data.total_cases} correct · {ci(data.accuracy_ci95)}</div></div>
          <div className="pb-1 text-right"><div className="text-[10.5px] text-mut">Median latency</div><div className="mt-0.5 text-[13px] font-semibold text-ink tabular">{formatNumber(data.median_latency_ms / 1000, 2)} s</div></div>
        </div>
        <ProgressBar className="mt-3" value={data.accuracy * 100} tone={highlight ? 'brand' : system === 'plain_llm' ? 'warn' : 'brand'} />

        <div className="mt-4 space-y-1.5 border-t border-line/70 pt-3 text-[11.5px]">
          <SystemRow label="False Verified rate" value={fvr == null ? 'Undefined' : pct(fvr)} tone={fvr == null ? 'muted' : fvr > 0 ? 'bad' : 'ok'} hint={fvr == null ? 'No Verified labels were issued, so the rate is undefined — not zero.' : `${data.incorrect_verified} wrong answer(s) among ${data.verified_count} Verified labels.`} />
          <SystemRow label="Verified labels" value={`${data.verified_count}`} hint={`${data.warning_count} Warning · ${data.cannot_answer_count} Cannot answer`} />
          <SystemRow label="False rejection rate" value={data.false_rejection_rate == null ? '—' : pct(data.false_rejection_rate)} hint={data.false_rejection_rate == null ? 'No correct verifiable answers to reject.' : `${data.correct_not_verified} correct answer(s) not labelled Verified (small-sample caveats commonly cause this).`} />
          <SystemRow label="Failed runs" value={`${data.failed_runs}`} tone={data.failed_runs > 0 ? 'bad' : 'muted'} />
          <SystemRow label="Average latency" value={`${formatNumber(data.average_latency_ms / 1000, 2)} s`} hint={`Cost per analysis: $${data.cost_per_analysis_usd.toFixed(2)} (local only)`} />
        </div>
      </div>
    </Card>
  )
}

function SystemRow({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: 'ok' | 'bad' | 'warn' | 'muted' }) {
  return (
    <div title={hint}>
      <div className="flex items-center justify-between gap-2">
        <span className="text-mut">{label}</span>
        <span className={cn('font-semibold tabular text-ink', tone === 'ok' && 'text-ok', tone === 'bad' && 'text-bad', tone === 'warn' && 'text-warn', tone === 'muted' && 'font-normal text-mut')}>{value}</span>
      </div>
      {hint && <div className="mt-0.5 text-[10px] leading-relaxed text-mut/80">{hint}</div>}
    </div>
  )
}

/* --------------------------------- Run modal --------------------------------- */

function RunBenchmarkModal({ open, onOpenChange, categoryOptions, onRun, loading, defaultName }: { open: boolean; onOpenChange: (v: boolean) => void; categoryOptions: { id: string; label: string; cases: number }[]; onRun: (payload: { benchmark_name?: string; categories?: string[] | null; systems?: string[] | null }) => void; loading: boolean; defaultName: string }) {
  const [name, setName] = useState(defaultName)
  const [selectedCategories, setSelectedCategories] = useState<string[]>([])
  const [selectedSystems, setSelectedSystems] = useState<string[]>(SYSTEM_ORDER)
  useEffect(() => {
    if (open) { setName(defaultName); setSelectedCategories(categoryOptions.map((c) => c.id)); setSelectedSystems(SYSTEM_ORDER) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  const toggleCat = (id: string) => setSelectedCategories((prev) => prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id])
  const toggleSys = (id: string) => setSelectedSystems((prev) => prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id])
  const caseCount = categoryOptions.filter((c) => selectedCategories.includes(c.id)).reduce((sum, c) => sum + c.cases, 0)
  const runCount = caseCount * selectedSystems.length
  const estSeconds = Math.max(5, Math.round(caseCount * ((selectedSystems.includes('aurelia') ? 3.3 : 0) + (selectedSystems.includes('llm_with_code') ? 2.9 : 0) + (selectedSystems.includes('plain_llm') ? 0.01 : 0))))
  const valid = selectedCategories.length > 0 && selectedSystems.length > 0 && !loading

  return (
    <Modal
      open={open} onOpenChange={(v) => { if (!loading) onOpenChange(v) }} size="lg"
      title="Run a new benchmark" description="Cases execute live against the seeded golden datasets. Every result is measured; nothing is sampled from a stored score table."
      footer={
        <>
          <Button variant="ghost" disabled={loading} onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button loading={loading} disabled={!valid} onClick={() => onRun({ benchmark_name: name.trim() || undefined, categories: selectedCategories.length === categoryOptions.length ? null : selectedCategories, systems: selectedSystems.length === SYSTEM_ORDER.length ? null : selectedSystems })}>
            <Play className="h-4 w-4" /> Run {runCount} case{runCount === 1 ? '' : 's'}
          </Button>
        </>
      }
    >
      <div className="space-y-5">
        <div>
          <label htmlFor="run-name" className="mb-1.5 block text-[11px] font-medium text-sec">Benchmark name</label>
          <input id="run-name" value={name} onChange={(e) => setName(e.target.value)} disabled={loading} maxLength={120} className="h-10 w-full rounded-lg border border-line bg-bg/50 px-3 text-sm text-ink transition focus:border-brand/55 disabled:opacity-60" placeholder="Name this run" />
        </div>

        <div>
          <div className="mb-2 flex items-center justify-between">
            <h4 className="text-[11px] font-semibold uppercase tracking-[0.1em] text-mut">Systems ({selectedSystems.length} of 3)</h4>
            <button onClick={() => setSelectedSystems(SYSTEM_ORDER)} className="text-[11px] text-brand hover:text-[#b9a2ff]">Select all</button>
          </div>
          <div className="grid gap-2 sm:grid-cols-3">
            {SYSTEM_ORDER.map((id) => {
              const meta = SYSTEM_META[id]; const Icon = meta.icon; const active = selectedSystems.includes(id)
              return (
                <button key={id} type="button" onClick={() => toggleSys(id)} disabled={loading} role="checkbox" aria-checked={active} className={cn('rounded-xl border p-3 text-left transition disabled:opacity-60', active ? 'border-brand/40 bg-brand/[0.07]' : 'border-line bg-surface hover:border-[#443c5b]')}>
                  <div className="flex items-center justify-between gap-2"><span className={cn('grid h-7 w-7 place-items-center rounded-lg', meta.chip)}><Icon className="h-3.5 w-3.5" /></span><span className={cn('grid h-4 w-4 place-items-center rounded border', active ? 'border-brand bg-brand text-[#100d1c]' : 'border-line bg-bg')}>{active && <Check className="h-2.5 w-2.5" strokeWidth={3} />}</span></div>
                  <div className="mt-2 text-[11.5px] font-semibold leading-tight text-ink">{meta.short}</div>
                </button>
              )
            })}
          </div>
          {!selectedSystems.includes('aurelia') && <p className="mt-2 flex items-start gap-1.5 text-[10.5px] leading-relaxed text-warn/90"><AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" /> Without AURELIA this run measures baselines only — there will be no trust labels or False Verified rate.</p>}
        </div>

        <div>
          <div className="mb-2 flex items-center justify-between">
            <h4 className="text-[11px] font-semibold uppercase tracking-[0.1em] text-mut">Categories ({selectedCategories.length} of {categoryOptions.length})</h4>
            <div className="flex gap-1.5 text-[11px]"><button onClick={() => setSelectedCategories(categoryOptions.map((c) => c.id))} className="text-brand hover:text-[#b9a2ff]">Select all</button><span className="text-mut">·</span><button onClick={() => setSelectedCategories([])} className="text-sec hover:text-ink">Clear</button></div>
          </div>
          <div className="grid gap-1.5 sm:grid-cols-2">
            {categoryOptions.map((c) => {
              const active = selectedCategories.includes(c.id)
              return (
                <button key={c.id} type="button" onClick={() => toggleCat(c.id)} disabled={loading} role="checkbox" aria-checked={active} className={cn('flex items-center gap-2.5 rounded-lg border px-3 py-2 text-left text-xs transition disabled:opacity-60', active ? 'border-brand/35 bg-brand/[0.06] text-ink' : 'border-line bg-surface text-sec hover:border-[#443c5b]')}>
                  <span className={cn('grid h-4 w-4 shrink-0 place-items-center rounded border', active ? 'border-brand bg-brand text-[#100d1c]' : 'border-line bg-bg')}>{active && <Check className="h-2.5 w-2.5" strokeWidth={3} />}</span>
                  <span className="min-w-0 flex-1 truncate">{c.label}</span>
                  <span className="shrink-0 text-[10px] text-mut">{c.cases} case{c.cases === 1 ? '' : 's'}</span>
                </button>
              )
            })}
          </div>
        </div>

        <div className="flex flex-col gap-2 rounded-xl border border-line bg-bg/35 px-3.5 py-3 text-[11px] sm:flex-row sm:items-center sm:justify-between">
          <div className="text-sec"><span className="font-semibold text-ink">{runCount} live executions</span> · {caseCount} case{caseCount === 1 ? '' : 's'} × {selectedSystems.length} system{selectedSystems.length === 1 ? '' : 's'}</div>
          <div className="inline-flex items-center gap-1.5 text-mut"><Timer className="h-3.5 w-3.5" /> Estimated ~{estSeconds < 60 ? `${estSeconds} s` : `${Math.round(estSeconds / 60)} min ${estSeconds % 60}s`}</div>
        </div>
        <p className="flex items-start gap-2 text-[10.5px] leading-relaxed text-mut"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand" /> Plain-LM and LM+code runs are local deterministic baselines. AURELIA runs start an isolated worker and independent verification for each case. Model files and datasets stay on this machine; no external LLM API is called.</p>
      </div>
    </Modal>
  )
}

/* --------------------------------- Case detail modal --------------------------------- */

function CaseDetailModal({ row, onOpenChange }: { row: BenchmarkResultRow | null; onOpenChange: (v: boolean) => void }) {
  return (
    <Modal
      open={!!row} onOpenChange={onOpenChange} size="lg"
      title={row ? `${row.case_id} · ${humanize(row.category)}` : 'Case detail'}
      description={row ? `${SYSTEM_META[row.system]?.short ?? row.system} · ${row.correct ? 'Graded correct' : 'Graded incorrect'}` : undefined}
      footer={<Button variant="secondary" onClick={() => onOpenChange(false)}>Close</Button>}
    >
      {row && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={row.correct ? 'ok' : 'bad'} dot>{row.correct ? 'Correct' : 'Incorrect'}</Badge>
            {row.trust_label ? <TrustBadge label={row.trust_label} size="sm" /> : <Badge tone="neutral">No trust label produced</Badge>}
            <Badge tone="neutral">{formatNumber(row.duration_ms / 1000, 2)} s</Badge>
            <Badge tone="neutral">Dataset: {row.dataset_name || (row.details as any)?.dataset || 'golden dataset'}</Badge>
          </div>
          <div>
            <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-[0.1em] text-mut">Question</div>
            <div className="rounded-xl border border-line bg-bg/35 px-4 py-3 text-[13px] leading-relaxed text-ink">{row.question}</div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="min-w-0 rounded-xl border border-line bg-surface p-3.5">
              <div className="mb-2 flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-mut"><Target className="h-3.5 w-3.5 text-brand" /> Expected answer</div>
              <div className="whitespace-pre-wrap break-words text-[12px] leading-relaxed text-sec">{row.expected || '—'}</div>
            </div>
            <div className={cn('min-w-0 rounded-xl border p-3.5', row.correct ? 'border-ok/25 bg-ok/[0.04]' : 'border-bad/25 bg-bad/[0.04]')}>
              <div className="mb-2 flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-mut">{row.correct ? <CheckCircle2 className="h-3.5 w-3.5 text-ok" /> : <XCircle className="h-3.5 w-3.5 text-bad" />} Actual answer</div>
              <div className="whitespace-pre-wrap break-words text-[12px] leading-relaxed text-sec">{row.actual || '—'}</div>
            </div>
          </div>
          {row.details && Object.keys(row.details).length > 0 && (
            <div>
              <div className="mb-1.5 flex items-center justify-between text-[10px] font-semibold uppercase tracking-[0.1em] text-mut">Grading & run details</div>
              <pre className="scrollbar-thin max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-xl border border-line bg-[#0d0c15] p-3.5 font-mono text-[10.5px] leading-relaxed text-[#c7c1d6]">{JSON.stringify(row.details, null, 2)}</pre>
            </div>
          )}
          <p className="flex items-start gap-2 text-[10.5px] leading-relaxed text-mut"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0" /> Each case is graded by a deterministic rule (value tolerance, group-value comparison, range, clarification behaviour or refusal). The grader never calls a language model.</p>
        </div>
      )}
    </Modal>
  )
}

function EvaluateSkeleton() {
  return (
    <div className="space-y-5">
      <Skeleton className="h-[68px] w-full" />
      <Skeleton className="h-[200px] w-full" />
      <div className="grid gap-4 lg:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-[330px]" />)}</div>
    </div>
  )
}
