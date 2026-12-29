import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle, ArrowRight, ArrowUp, BarChart3, BookOpen, Check, CheckCircle2, ChevronDown, CircleDot, ClipboardCheck, Clock, Code2,
  Copy, Database, FileCode2, HelpCircle, Info, Lightbulb, ListChecks, Loader2, MessageSquare, Pencil, Play, Plus, RefreshCw, Send,
  ShieldCheck, Sparkles, Square, Table2, Terminal, ThumbsDown, Trash2, X, XCircle,
} from 'lucide-react'
import { api, getErrorMessage } from '../lib/api'
import { cn, formatNumber, humanize, STATUS_LABELS, timeAgo } from '../lib/format'
import type { Analysis, AnalysisPlan, AnalysisResult, ChatMessage, DatasetProfile, SystemStatus, VerificationCheck } from '../lib/types'
import { useAppStore, toast } from '../state/store'
import ChartViewer from '../components/ChartViewer'
import SimpleTable from '../components/SimpleTable'
import TrustBadge from '../components/TrustBadge'
import { CheckItem } from '../components/ChecksList'
import { Badge, Button, Card, CardHeader, EmptyState, ErrorBlock, LoadingBlock, Segmented, Skeleton } from '../components/ui'

const CodeViewer = lazy(() => import('../components/CodeViewer'))

const IN_PROGRESS = ['executing', 'verifying', 'approved', 'planning']
const TERMINAL = ['completed', 'completed_with_warning', 'failed', 'cancelled']
const FALLBACK_SUGGESTIONS = ['Summarise the key statistics of this dataset', 'Which groups differ the most?', 'Show the correlation between numeric columns', 'Find outliers in the numeric columns']

const METRIC_LABELS: Record<string, string> = {
  p_value: 'p-value', statistic: 'Test statistic', r2: 'R²', adj_r2: 'Adjusted R²', mae: 'MAE', rmse: 'RMSE', mape_pct: 'MAPE',
  baseline_mae: 'Baseline MAE', baseline_rmse: 'Baseline RMSE', baseline_mape_pct: 'Baseline MAPE', mae_improvement_pct: 'MAE improvement',
  silhouette: 'Silhouette', f_statistic: 'F statistic', t_statistic: 't statistic', coef: 'Coefficient', r: 'Correlation', slope: 'Slope',
  intercept: 'Intercept', aic: 'AIC', bic: 'BIC', vif_max: 'Max VIF', horizon: 'Horizon', n_clusters: 'Clusters', outliers: 'Outliers',
  forecast_1: 'Next forecast', seasonal_strength: 'Seasonal strength', trend_strength: 'Trend strength', accuracy: 'Accuracy',
}
function metricLabel(key: string): string {
  const base = key.split('::')[0]
  const suffix = key.includes('::') ? key.split('::').slice(1).join(' · ') : ''
  const label = METRIC_LABELS[base] ?? humanize(base)
  return suffix ? `${label} · ${suffix}` : label
}
function metricValue(key: string, value: any): string {
  if (typeof value !== 'number') return String(value)
  const base = key.split('::')[0]
  if (base === 'p_value') return value < 0.0001 ? value.toExponential(3) : formatNumber(value, 4)
  if (key.includes('improvement') || base === 'mape_pct' || base === 'baseline_mape_pct') return `${formatNumber(value, 2)}%`
  if (base === 'r2' || base === 'adj_r2' || base === 'silhouette') return formatNumber(value, 3)
  return formatNumber(value, 4)
}

export default function AskPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const queryClient = useQueryClient()
  const { activeDatasetId, activeSessionId, activeAnalysisId, setActiveSessionId, setActiveAnalysisId, startNewChat } = useAppStore()
  const [question, setQuestion] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const datasetsQuery = useQuery({ queryKey: ['datasets', 'all'], queryFn: () => api.listDatasets(1, 100) })
  const dataset = datasetsQuery.data?.items.find((d) => d.dataset_id === activeDatasetId) ?? null
  const profileQuery = useQuery({ queryKey: ['dataset', activeDatasetId, 'profile'], queryFn: () => api.profile(activeDatasetId!), enabled: !!activeDatasetId })
  const profile = profileQuery.data ?? null

  const messagesQuery = useQuery({
    queryKey: ['session', activeSessionId, 'messages'],
    queryFn: () => api.sessionMessages(activeSessionId!),
    enabled: !!activeSessionId,
  })
  const messages: ChatMessage[] = messagesQuery.data?.messages ?? []

  const analysisQuery = useQuery({
    queryKey: ['analysis', activeAnalysisId],
    queryFn: () => api.getAnalysis(activeAnalysisId!),
    enabled: !!activeAnalysisId,
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return status && ['executing', 'verifying', 'approved'].includes(status) ? 1200 : false
    },
  })
  const analysis: Analysis | null = analysisQuery.data ?? null
  const plan: AnalysisPlan | null = analysis?.plan ?? null
  const status = analysis?.status ?? null
  const resultReady = !!activeAnalysisId && (status === 'completed' || status === 'completed_with_warning')

  const resultQuery = useQuery({
    queryKey: ['analysis', activeAnalysisId, 'result'],
    queryFn: () => api.result(activeAnalysisId!),
    enabled: resultReady,
    staleTime: Infinity,
    retry: 2,
  })

  // Keep the session in sync when an analysis is opened directly or after creation.
  useEffect(() => {
    if (analysis?.session_id && analysis.session_id !== activeSessionId) setActiveSessionId(analysis.session_id)
  }, [analysis?.session_id, activeSessionId, setActiveSessionId])

  // When an existing conversation is opened with no explicit selection, focus its latest analysis.
  useEffect(() => {
    if (!activeSessionId || activeAnalysisId) return
    const latest = [...messages].reverse().find((m) => m.analysis_id)
    if (latest?.analysis_id) setActiveAnalysisId(latest.analysis_id)
  }, [messages, activeSessionId, activeAnalysisId, setActiveAnalysisId])

  // Refresh conversation history and cached result when an analysis reaches a terminal state.
  useEffect(() => {
    if (!activeAnalysisId || !status || !TERMINAL.includes(status)) return
    const t = window.setTimeout(() => {
      if (activeSessionId) queryClient.invalidateQueries({ queryKey: ['session', activeSessionId, 'messages'] })
      queryClient.invalidateQueries({ queryKey: ['sessions'] })
      if (status === 'completed' || status === 'completed_with_warning') queryClient.invalidateQueries({ queryKey: ['analysis', activeAnalysisId, 'result'] })
      queryClient.invalidateQueries({ queryKey: ['analyses', 'list'] })
    }, 150)
    return () => window.clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status, activeAnalysisId])

  // Accept a suggested question handed over from the Data workspace.
  useEffect(() => {
    const handoff = (location.state as any)?.question
    if (typeof handoff === 'string' && handoff.trim()) {
      setQuestion(handoff)
      navigate(location.pathname, { replace: true, state: null })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const ask = useCallback(async (text?: string) => {
    const q = (text ?? question).trim()
    if (!q || submitting) return
    if (!activeDatasetId) { toast.error('No dataset selected', 'Load or select a dataset in the Data workspace first.'); return }
    setSubmitting(true)
    try {
      const created = await api.createAnalysis({ dataset_id: activeDatasetId, question: q, session_id: activeSessionId ?? undefined })
      queryClient.setQueryData(['analysis', created.analysis_id], created)
      setQuestion('')
      if (created.session_id) {
        setActiveSessionId(created.session_id)
        queryClient.invalidateQueries({ queryKey: ['session', created.session_id, 'messages'] })
      }
      setActiveAnalysisId(created.analysis_id)
      queryClient.invalidateQueries({ queryKey: ['sessions'] })
      if (created.status === 'awaiting_clarification') toast.info('A clarification is needed', 'Answer the question on the plan panel to continue.')
      else if (created.status === 'awaiting_approval') toast.info('Plan ready for review', 'Check the steps and assumptions before approving execution.')
    } catch (err) {
      toast.error('Could not start the analysis', getErrorMessage(err))
    } finally { setSubmitting(false) }
  }, [question, submitting, activeDatasetId, activeSessionId, queryClient, setActiveAnalysisId, setActiveSessionId])

  const onNewChat = () => { setQuestion(''); startNewChat() }

  if (datasetsQuery.isLoading) return <LoadingBlock label="Loading workspace…" />
  if (!dataset) {
    return (
      <EmptyState
        icon={<Database className="h-5 w-5" />}
        title="No dataset is active"
        message="AURELIA answers questions only from your active dataset. Load a sample or upload a file to begin."
        action={<Button onClick={() => navigate('/data')}>Open Data workspace <ArrowRight className="h-4 w-4" /></Button>}
        className="min-h-[420px]"
      />
    )
  }

  const suggestions = profile?.suggestions?.length ? profile.suggestions.slice(0, 4) : FALLBACK_SUGGESTIONS
  const hasConversation = !!activeSessionId || !!activeAnalysisId || messages.length > 0

  if (!hasConversation) {
    return (
      <div className="mx-auto max-w-4xl">
        <div className="relative overflow-hidden rounded-2xl border border-line bg-surface/80 px-5 py-9 text-center sm:px-10 sm:py-12">
          <div className="grid-lines pointer-events-none absolute inset-0 opacity-60 [mask-image:radial-gradient(ellipse_at_center,black,transparent_72%)]" />
          <div className="relative">
            <Badge tone="brand" className="mb-4 px-3 py-1"><Sparkles className="h-3 w-3" /> Local model · verified analytics</Badge>
            <h2 className="text-[28px] font-semibold leading-[1.15] tracking-[-0.035em] text-gradient sm:text-[38px]">What do you want to know<br className="hidden sm:block" /> about your data?</h2>
            <p className="mx-auto mt-3 max-w-xl text-sm leading-relaxed text-sec">Ask in plain language. AURELIA builds a plan, shows it to you for approval, computes it in an isolated worker, then verifies the answer independently before it earns a trust label.</p>
          </div>
        </div>

        <div className="mx-auto mt-5 max-w-3xl">
          <Composer value={question} onChange={setQuestion} onSubmit={() => ask()} loading={submitting} datasetName={dataset.name} rows={dataset.rows} autoFocus />
          <div className="mt-5">
            <div className="mb-2.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.1em] text-mut"><Lightbulb className="h-3.5 w-3.5 text-brand" /> Try one of these</div>
            <div className="grid gap-2 sm:grid-cols-2">
              {suggestions.map((s) => (
                <button key={s} onClick={() => ask(s)} disabled={submitting} className="group flex items-center justify-between gap-3 rounded-xl border border-line bg-surface/70 px-4 py-3 text-left text-[12.5px] leading-snug text-sec transition hover:border-brand/40 hover:bg-brand/[0.06] hover:text-ink disabled:opacity-50">
                  <span>{s}</span>
                  <ArrowUp className="h-3.5 w-3.5 shrink-0 rotate-45 text-mut transition group-hover:rotate-0 group-hover:text-brand" />
                </button>
              ))}
            </div>
          </div>
          <div className="mt-6 flex flex-wrap items-center justify-center gap-x-5 gap-y-1.5 text-[11px] text-mut">
            <span className="inline-flex items-center gap-1.5"><ShieldCheck className="h-3.5 w-3.5 text-ok" /> Deterministic verification</span>
            <span className="inline-flex items-center gap-1.5"><Code2 className="h-3.5 w-3.5 text-info" /> Python + SQL recomputation</span>
            <span className="inline-flex items-center gap-1.5"><Terminal className="h-3.5 w-3.5 text-brand" /> Isolated worker — no external API</span>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(250px,280px)_minmax(280px,320px)_minmax(0,1fr)]">
      {/* Column 1 — conversation */}
      <Card className="flex max-h-[560px] flex-col overflow-hidden xl:sticky xl:top-[86px] xl:h-[calc(100vh-156px)] xl:max-h-none">
        <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-3">
          <div className="flex min-w-0 items-center gap-2">
            <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-brandm/70 text-[#cdbdff]"><MessageSquare className="h-3.5 w-3.5" /></span>
            <div className="min-w-0"><div className="truncate text-sm font-semibold text-ink">Conversation</div><div className="truncate text-[10.5px] text-mut">{dataset.name} · v{dataset.current_version}</div></div>
          </div>
          <Button variant="ghost" size="sm" onClick={onNewChat} className="h-8 shrink-0 px-2 text-sec" title="Start a new conversation"><Plus className="h-3.5 w-3.5" /> New</Button>
        </div>
        <div className="scrollbar-thin min-h-0 flex-1 space-y-3 overflow-y-auto px-3.5 py-3.5">
          {messagesQuery.isLoading && activeSessionId && <div className="space-y-3"><Skeleton className="ml-auto h-12 w-4/5" /><Skeleton className="h-24 w-full" /></div>}
          {messages.filter((m) => m.content || m.analysis_id === activeAnalysisId || m.role === 'user').map((m) => (
            <MessageBubble key={m.message_id} message={m} activeAnalysisId={activeAnalysisId} analysisStatus={status} onOpen={(id) => setActiveAnalysisId(id)} />
          ))}
          {status && ['executing', 'verifying', 'approved'].includes(status) && (
            <div className="flex items-start gap-2.5 rounded-xl border border-brand/20 bg-brand/[0.055] p-3">
              <Loader2 className="mt-0.5 h-4 w-4 shrink-0 animate-spin text-brand" />
              <div className="min-w-0">
                <div className="text-xs font-medium text-ink">Working on your answer…</div>
                <div className="mt-0.5 text-[11px] text-sec">Current stage: {humanize(status === 'verifying' ? 'verifying independently' : status === 'approved' ? 'starting sandbox' : status)}. Results will appear on the right.</div>
              </div>
            </div>
          )}
          {!messagesQuery.isLoading && messages.length === 0 && !activeAnalysisId && <div className="px-2 py-6 text-center text-xs text-mut">No messages yet.</div>}
        </div>
        <div className="border-t border-line bg-surface/60 p-3">
          <Composer value={question} onChange={setQuestion} onSubmit={() => ask()} loading={submitting} compact datasetName={dataset.name} rows={dataset.rows} disabled={analysis ? ['executing', 'verifying', 'approved'].includes(analysis.status) : false} />
        </div>
      </Card>

      {/* Column 2 — plan */}
      <Card className="flex flex-col overflow-hidden xl:sticky xl:top-[86px] xl:max-h-[calc(100vh-156px)]">
        <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-3">
          <div className="flex min-w-0 items-center gap-2">
            <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-info/10 text-info"><ListChecks className="h-3.5 w-3.5" /></span>
            <div className="min-w-0"><div className="truncate text-sm font-semibold text-ink">Analysis plan</div><div className="truncate text-[10.5px] text-mut">{plan?.version ? `Version ${plan.version}` : 'No plan yet'}</div></div>
          </div>
          {plan?.model?.intent_model && <Badge tone="neutral" className="shrink-0">Local model</Badge>}
        </div>
        <div className="flex min-h-0 flex-1 flex-col">
          <PlanColumn
            analysis={analysis} plan={plan} profile={profile} loading={!!activeAnalysisId && analysisQuery.isLoading}
            error={analysisQuery.isError ? getErrorMessage(analysisQuery.error) : null}
            onRetry={() => analysisQuery.refetch()}
            onUpdated={(updated) => {
              if (updated.analysis_id) queryClient.setQueryData(['analysis', updated.analysis_id], updated)
              queryClient.invalidateQueries({ queryKey: ['session', activeSessionId, 'messages'] })
              queryClient.invalidateQueries({ queryKey: ['sessions'] })
            }}
          />
        </div>
      </Card>

      {/* Column 3 — execution / results */}
      <div className="min-w-0">
        <ResultColumn
          analysis={analysis} plan={plan} result={resultQuery.data ?? null} resultLoading={resultQuery.isLoading}
          resultError={resultQuery.isError ? getErrorMessage(resultQuery.error) : null}
          onRetryResult={() => resultQuery.refetch()}
          onNewChat={onNewChat}
          onOpenVerify={() => navigate('/verify')}
          activeAnalysisId={activeAnalysisId}
        />
      </div>
    </div>
  )
}

/* =================================== Composer =================================== */

function Composer({ value, onChange, onSubmit, loading, compact = false, datasetName, rows, autoFocus, disabled }: { value: string; onChange: (v: string) => void; onSubmit: () => void; loading: boolean; compact?: boolean; datasetName: string; rows?: number; autoFocus?: boolean; disabled?: boolean }) {
  const ref = useRef<HTMLTextAreaElement>(null)
  const submitDisabled = disabled || loading || !value.trim()
  return (
    <div className={cn('rounded-xl border border-line bg-[#120f1d] transition focus-within:border-brand/50 focus-within:shadow-[0_0_0_3px_rgba(152,117,245,0.09)]', compact ? 'p-2.5' : 'p-3.5 shadow-[0_24px_60px_-24px_rgba(0,0,0,0.7)]')}>
      <textarea
        ref={ref}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); if (!submitDisabled) onSubmit() } }}
        rows={compact ? 2 : 3}
        autoFocus={autoFocus}
        disabled={disabled}
        placeholder={compact ? 'Ask a follow-up…' : 'e.g. Which region has the highest average sales?'}
        className="w-full resize-none bg-transparent text-[13px] leading-relaxed text-ink outline-none placeholder:text-mut disabled:opacity-60"
        aria-label="Ask a question about your data"
      />
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-1.5 text-[10.5px] text-mut">
          <Database className="h-3 w-3 shrink-0 text-brand" />
          <span className="truncate">{datasetName}{rows !== undefined ? ` · ${formatNumber(rows, 0)} rows` : ''}</span>
          {!compact && <span className="hidden items-center gap-1 sm:inline-flex"><span className="mx-1 text-mut/40">·</span><Sparkles className="h-3 w-3 text-brand" /> local model only</span>}
        </div>
        <Button size={compact ? 'sm' : 'md'} onClick={onSubmit} disabled={submitDisabled} loading={loading} className={cn(!compact && 'h-9 px-4')} aria-label="Send question">
          {!loading && <Send className="h-3.5 w-3.5" />} {loading ? 'Planning…' : compact ? 'Ask' : 'Ask AURELIA'}
        </Button>
      </div>
      {!compact && <div className="mt-1.5 px-0.5 text-[10px] text-mut">Enter to ask · Shift + Enter for a new line. Nothing executes until you approve the plan.</div>}
    </div>
  )
}

/* =================================== Messages =================================== */

function MessageBubble({ message, activeAnalysisId, analysisStatus, onOpen }: { message: ChatMessage; activeAnalysisId: string | null; analysisStatus: string | null; onOpen: (id: string) => void }) {
  const isUser = message.role === 'user'
  const isActive = message.analysis_id === activeAnalysisId
  const isPending = !isUser && isActive && analysisStatus !== null && ['executing', 'verifying', 'approved', 'planning'].includes(analysisStatus) && (!message.content || message.content.startsWith('Proposed analysis') === false)
  if (isUser) {
    return (
      <div className="flex justify-end">
        <div className="max-w-[92%] rounded-2xl rounded-br-md border border-brand/25 bg-brandm/60 px-3.5 py-2.5 text-[12.5px] leading-relaxed text-[#eee9fb]">{message.content}</div>
      </div>
    )
  }
  return (
    <div className="flex items-start gap-2.5">
      <span className="mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-lg bg-gradient-to-br from-brand to-[#5b3bc4] text-white"><Sparkles className="h-3 w-3" /></span>
      <div className={cn('min-w-0 flex-1 rounded-xl border bg-surface px-3.5 py-2.5', isActive ? 'border-brand/25' : 'border-line/75')}>
        <div className="mb-1 flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] font-semibold text-ink">AURELIA</span>
          {message.trust_label && <TrustBadge label={message.trust_label} size="sm" />}
          {isActive && <Badge tone="brand" className="text-[9.5px]">Viewing</Badge>}
          <span className="ml-auto text-[10px] text-mut">{timeAgo(message.created_at)}</span>
        </div>
        {isPending ? (
          <div className="space-y-1.5 py-1"><Skeleton className="h-3 w-5/6" /><Skeleton className="h-3 w-2/3" /></div>
        ) : message.content ? (
          <p className="whitespace-pre-wrap break-words text-[12px] leading-relaxed text-sec">{message.content}</p>
        ) : (
          <p className="text-[11.5px] italic text-mut">No assistant message was recorded.</p>
        )}
        {message.analysis_id && !isActive && (
          <button onClick={() => onOpen(message.analysis_id!)} className="mt-2 inline-flex items-center gap-1 text-[11px] font-medium text-brand transition hover:text-[#b9a2ff]">Open this analysis <ArrowRight className="h-3 w-3" /></button>
        )}
      </div>
    </div>
  )
}

/* =================================== Plan column =================================== */

function PlanColumn({ analysis, plan, profile, loading, error, onRetry, onUpdated }: { analysis: Analysis | null; plan: AnalysisPlan | null; profile: DatasetProfile | null; loading: boolean; error: string | null; onRetry: () => void; onUpdated: (a: Analysis) => void }) {
  const [busy, setBusy] = useState<string | null>(null)
  const [clarifyText, setClarifyText] = useState('')
  const [editOpen, setEditOpen] = useState(false)

  useEffect(() => { setEditOpen(false); setClarifyText(''); setBusy(null) }, [analysis?.analysis_id, plan?.version])

  if (loading) return <div className="p-4"><LoadingBlock label="Fetching plan…" className="border-0" /></div>
  if (error) return <div className="p-4"><ErrorBlock title="Plan unavailable" message={error} onRetry={onRetry} /></div>
  if (!analysis) return <PlanPlaceholder />

  const id = analysis.analysis_id
  const resultReady = analysis.status === 'completed' || analysis.status === 'completed_with_warning'

  const approveAndRun = async () => {
    if (!plan) return
    setBusy('approve')
    try {
      const approved = await api.approve(id, plan.plan_id, true)
      onUpdated(approved)
      await api.execute(id, plan.plan_id)
      toast.success('Plan approved', 'Execution started in the isolated analytics worker.')
      onUpdated({ ...approved, status: 'executing', current_stage: 'executing' })
    } catch (err) {
      toast.error('Could not start execution', getErrorMessage(err))
      onRetry()
    } finally { setBusy(null) }
  }

  const reject = async () => {
    if (!plan) return
    setBusy('reject')
    try {
      const rejected = await api.approve(id, plan.plan_id, false)
      onUpdated(rejected)
      toast.info('Plan rejected', 'No calculation was executed.')
    } catch (err) { toast.error('Could not reject the plan', getErrorMessage(err)); onRetry() } finally { setBusy(null) }
  }

  const cancel = async () => {
    setBusy('cancel')
    try {
      const cancelled = await api.cancel(id)
      onUpdated(cancelled)
      toast.info('Analysis cancelled', 'The running or pending analysis was cancelled.')
    } catch (err) { toast.error('Could not cancel', getErrorMessage(err)); onRetry() } finally { setBusy(null) }
  }

  const clarify = async () => {
    const answer = clarifyText.trim()
    if (!answer) return
    setBusy('clarify')
    try {
      const updated = await api.clarify(id, answer)
      setClarifyText('')
      onUpdated(updated)
      toast.success('Clarification applied', updated.status === 'awaiting_approval' ? 'A new plan is ready for your approval.' : 'The plan was updated.')
    } catch (err) { toast.error('Could not apply clarification', getErrorMessage(err)) } finally { setBusy(null) }
  }

  const saveEdit = async (overrides: Record<string, any>) => {
    setBusy('edit')
    try {
      const updated = await api.editPlan(id, overrides)
      onUpdated(updated)
      setEditOpen(false)
      toast.success('Plan updated', `Plan version ${updated.plan?.version ?? ''} was revalidated against the dataset schema.`)
    } catch (err) { toast.error('Plan edit was rejected', getErrorMessage(err)) } finally { setBusy(null) }
  }

  if (analysis.status === 'awaiting_clarification') {
    const q = analysis.clarification_question || plan?.clarification_question || 'I need more information to build a valid plan.'
    const question = analysis.original_question || analysis.question
    return (
      <div className="scrollbar-thin min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
        <div className="flex items-center gap-2">
          <Badge tone="info" dot>Needs clarification</Badge>
          {plan && <Badge tone="neutral">Plan v{plan.version}</Badge>}
        </div>
        <div className="rounded-xl border border-info/25 bg-info/[0.055] p-3.5">
          <div className="flex items-start gap-2.5">
            <HelpCircle className="mt-0.5 h-4 w-4 shrink-0 text-info" />
            <div>
              <div className="text-xs font-semibold text-ink">AURELIA needs one detail</div>
              <p className="mt-1.5 text-[12px] leading-relaxed text-sec">{q}</p>
            </div>
          </div>
        </div>
        <div className="rounded-lg border border-line/70 bg-bg/35 px-3 py-2 text-[11px] leading-relaxed text-mut">Original question: “{question}”</div>
        <div>
          <label htmlFor="clarify-answer" className="mb-1.5 block text-[11px] font-medium text-sec">Your answer</label>
          <textarea id="clarify-answer" value={clarifyText} onChange={(e) => setClarifyText(e.target.value)} rows={3} placeholder="e.g. marks — or the exact column name" onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); if (clarifyText.trim() && !busy) clarify() } }} className="w-full resize-none rounded-lg border border-line bg-bg/50 px-3 py-2.5 text-[12.5px] text-ink transition focus:border-brand/55" />
          <Button className="mt-2 w-full" loading={busy === 'clarify'} disabled={!clarifyText.trim() || (!!busy && busy !== 'clarify')} onClick={clarify}><Send className="h-3.5 w-3.5" /> Continue planning</Button>
          <button onClick={cancel} disabled={!!busy} className="mt-2 w-full text-center text-[11px] text-mut transition hover:text-bad">Cancel this analysis</button>
        </div>
        {plan?.steps && plan.steps.length > 0 && <StepsList steps={plan.steps} dim />}
      </div>
    )
  }

  if (analysis.status === 'planning') {
    return (
      <div className="space-y-3 p-4">
        <div className="flex items-center gap-2"><Badge tone="brand" dot>Planning</Badge><span className="text-[11px] text-mut">local intent model</span></div>
        <LoadingBlock label="Interpreting the question and validating columns…" />
      </div>
    )
  }

  if (analysis.status === 'failed' && !(analysis.trust_label === 'cannot_answer' && !plan)) {
    return (
      <div className="scrollbar-thin min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
        <div className="flex flex-wrap items-center gap-2">
          {analysis.trust_label ? <TrustBadge label={analysis.trust_label} /> : <Badge tone="bad" dot>Failed</Badge>}
          {plan && <Badge tone="neutral">Plan v{plan.version}</Badge>}
        </div>
        <div className="rounded-xl border border-bad/25 bg-bad/[0.055] p-3.5">
          <div className="flex items-start gap-2.5">
            <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-bad" />
            <div>
              <div className="text-xs font-semibold text-ink">{analysis.trust_label === 'cannot_answer' ? 'AURELIA cannot answer this' : 'The analysis did not complete'}</div>
              <p className="mt-1.5 text-[12px] leading-relaxed text-sec">{analysis.error || 'No further detail was returned.'}</p>
            </div>
          </div>
        </div>
        {analysis.error && <p className="text-[11px] leading-relaxed text-mut">No numbers were produced or guessed. Rephrase the question with a metric column and a group, or load a dataset that covers the topic.</p>}
        {analysis.status === 'failed' && analysis.trust_label !== 'cannot_answer' && plan && (
          <Button variant="secondary" size="sm" onClick={() => onUpdated(analysis)}><ShieldCheck className="h-3.5 w-3.5" /> See verification</Button>
        )}
      </div>
    )
  }

  if (analysis.status === 'cancelled') {
    return (
      <div className="space-y-3 p-4">
        <Badge tone="neutral" dot>Cancelled</Badge>
        <div className="rounded-xl border border-line bg-bg/35 p-3.5 text-xs leading-relaxed text-sec">This analysis was cancelled before a verified result was produced. No calculation is shown.</div>
        {plan?.summary && <div className="text-[11px] leading-relaxed text-mut">Last proposed plan: {plan.summary}</div>}
      </div>
    )
  }

  if (!plan) return <PlanPlaceholder />

  const awaiting = analysis.status === 'awaiting_approval'
  const approvedOrLater = ['approved', 'executing', 'verifying', 'completed', 'completed_with_warning'].includes(analysis.status)

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="scrollbar-thin min-h-0 flex-1 overflow-y-auto p-4">
      {/* status row */}
      <div className="flex flex-wrap items-center gap-2">
        {awaiting && <Badge tone="warn" dot>Needs your approval</Badge>}
        {analysis.status === 'approved' && <Badge tone="brand" dot>Approved · starting</Badge>}
        {analysis.status === 'executing' && <Badge tone="brand" dot><Loader2 className="h-2.5 w-2.5 animate-spin" /> Executing in sandbox</Badge>}
        {analysis.status === 'verifying' && <Badge tone="info" dot><Loader2 className="h-2.5 w-2.5 animate-spin" /> Independent verification</Badge>}
        {resultReady && analysis.trust_label && <TrustBadge label={analysis.trust_label} size="sm" />}
        <Badge tone="neutral">v{plan.version}</Badge>
        <Badge tone="brand" className="capitalize">{humanize(plan.intent)}</Badge>
      </div>

      {plan.summary && (
        <div className="mt-3 rounded-xl border border-line bg-bg/35 px-3.5 py-3">
          <div className="text-[10px] font-semibold uppercase tracking-[0.1em] text-mut">What this will do</div>
          <p className="mt-1.5 text-[12.5px] leading-relaxed text-ink">{plan.summary}</p>
        </div>
      )}

      {/* model provenance */}
      {plan.model && (
        <div className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[10.5px] text-mut">
          <span className="inline-flex items-center gap-1"><Sparkles className="h-3 w-3 text-brand" /> {plan.model.intent_model ?? 'local model'}</span>
          {typeof plan.model.model_confidence === 'number' && <span>confidence {(plan.model.model_confidence * 100).toFixed(0)}%</span>}
          {plan.model.intent_override && <span className="text-info">deterministic rule override</span>}
        </div>
      )}

      {/* validation */}
      {plan.validation?.errors?.length > 0 && (
        <div className="mt-3 rounded-lg border border-bad/25 bg-bad/[0.055] p-3 text-[11.5px] leading-relaxed text-bad">
          {plan.validation.errors.map((e, i) => <div key={i} className="flex items-start gap-1.5"><XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" /> {e}</div>)}
        </div>
      )}
      {plan.validation?.warnings?.length > 0 && (
        <div className="mt-3 rounded-lg border border-warn/20 bg-warn/[0.045] p-3 text-[11px] leading-relaxed text-warn/90">
          <div className="mb-1 flex items-center gap-1.5 font-semibold"><AlertTriangle className="h-3.5 w-3.5" /> Plan notes</div>
          <ul className="list-disc space-y-1 pl-4">{plan.validation.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
        </div>
      )}

      {/* editor */}
      {awaiting && editOpen ? (
        <PlanEditor plan={plan} profile={profile} saving={busy === 'edit'} onSave={saveEdit} onCancel={() => setEditOpen(false)} />
      ) : (
        <>
          <StepsList steps={plan.steps} className="mt-4" />

          {plan.assumptions?.length > 0 && (
            <details className="group mt-3 rounded-xl border border-line bg-surface/60 px-3.5 py-2.5" open>
              <summary className="flex cursor-pointer list-none items-center justify-between text-[11px] font-semibold text-sec"><span className="inline-flex items-center gap-1.5"><BookOpen className="h-3.5 w-3.5 text-brand" /> Assumptions ({plan.assumptions.length})</span><ChevronDown className="h-3.5 w-3.5 text-mut transition group-open:rotate-180" /></summary>
              <ul className="mt-2 space-y-1.5 pl-4 text-[11.5px] leading-relaxed text-sec list-disc marker:text-mut/70">{plan.assumptions.map((a, i) => <li key={i}>{a}</li>)}</ul>
            </details>
          )}
          {plan.limitations?.length > 0 && (
            <details className="group mt-2 rounded-xl border border-line bg-surface/60 px-3.5 py-2.5">
              <summary className="flex cursor-pointer list-none items-center justify-between text-[11px] font-semibold text-sec"><span className="inline-flex items-center gap-1.5"><Info className="h-3.5 w-3.5 text-warn" /> Limitations ({plan.limitations.length})</span><ChevronDown className="h-3.5 w-3.5 text-mut transition group-open:rotate-180" /></summary>
              <ul className="mt-2 space-y-1.5 pl-4 text-[11.5px] leading-relaxed text-sec list-disc marker:text-mut/70">{plan.limitations.map((a, i) => <li key={i}>{a}</li>)}</ul>
            </details>
          )}
          {plan.verification_methods?.length > 0 && (
            <div className="mt-3">
              <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-[0.1em] text-mut">Independent verification</div>
              <div className="flex flex-wrap gap-1.5">{plan.verification_methods.map((m, i) => <span key={i} className="inline-flex items-center gap-1 rounded-md border border-info/20 bg-info/[0.05] px-2 py-1 text-[10.5px] text-info/90"><ShieldCheck className="h-3 w-3" /> {m}</span>)}</div>
            </div>
          )}
          {plan.knowledge_refs && plan.knowledge_refs.length > 0 && (
            <details className="group mt-3 rounded-xl border border-line bg-surface/60 px-3.5 py-2.5">
              <summary className="flex cursor-pointer list-none items-center justify-between text-[11px] font-semibold text-sec"><span className="inline-flex items-center gap-1.5"><BookOpen className="h-3.5 w-3.5 text-info" /> Method notes ({plan.knowledge_refs.length})</span><ChevronDown className="h-3.5 w-3.5 text-mut transition group-open:rotate-180" /></summary>
              <div className="mt-2 space-y-2.5">{plan.knowledge_refs.map((k, i) => <div key={i}><div className="text-[11px] font-semibold text-ink">{k.title} · {k.heading}</div><p className="mt-1 text-[11px] leading-relaxed text-sec">{k.content.slice(0, 420)}{k.content.length > 420 ? '…' : ''}</p></div>)}</div>
            </details>
          )}
        </>
      )}

      </div>

      {/* actions — fixed footer so approval controls stay visible while the plan scrolls */}
      {awaiting ? (
        <div className="shrink-0 space-y-2 border-t border-line bg-surface/95 px-4 py-3.5">
          <Button className="w-full" size="lg" loading={busy === 'approve'} disabled={!!busy || !plan.validation?.valid} onClick={approveAndRun}><Play className="h-4 w-4" /> Approve & run analysis</Button>
          <div className="flex gap-2">
            <Button variant="secondary" size="sm" className="flex-1" disabled={!!busy} onClick={() => setEditOpen(true)}><Pencil className="h-3.5 w-3.5" /> Edit plan</Button>
            <Button variant="ghost" size="sm" className="flex-1 text-mut hover:text-bad" disabled={!!busy} loading={busy === 'reject'} onClick={reject}>Reject</Button>
          </div>
          <p className="text-center text-[10.5px] leading-relaxed text-mut">Nothing has been computed yet. Approving runs the plan exactly as shown above.</p>
        </div>
      ) : approvedOrLater && ['approved', 'executing'].includes(analysis.status) ? (
        <div className="shrink-0 space-y-2 border-t border-line bg-surface/95 px-4 py-3.5">
          <div className="rounded-lg border border-brand/20 bg-brand/[0.05] px-3 py-2.5 text-[11.5px] leading-relaxed text-sec"><span className="font-medium text-ink">Plan approved.</span> {analysis.status === 'executing' ? 'The worker is computing and an independent verifier will recompute the answer.' : 'Execution is starting in the isolated worker.'}</div>
          <Button variant="ghost" size="sm" className="w-full text-mut hover:text-bad" loading={busy === 'cancel'} disabled={!!busy} onClick={cancel}><Square className="h-3 w-3" /> Cancel analysis</Button>
        </div>
      ) : (
        <div className="shrink-0 flex flex-wrap items-center gap-2 border-t border-line bg-surface/95 px-4 py-3.5 text-[11px] text-mut">
          {resultReady ? <><CheckCircle2 className="h-3.5 w-3.5 text-ok" /> Plan executed and verified · {analysis.trust_label ? humanize(analysis.trust_label) : 'complete'}</> : analysis.status === 'verifying' ? <><Loader2 className="h-3.5 w-3.5 animate-spin text-info" /> Independent checks are running…</> : analysis.status === 'cancelled' ? 'Cancelled' : 'Plan v' + plan.version}
        </div>
      )}
    </div>
  )
}

function PlanPlaceholder() {
  return (
    <div className="p-4">
      <div className="rounded-xl border border-dashed border-line bg-bg/25 p-4">
        <div className="flex items-center gap-2 text-xs font-semibold text-ink"><ListChecks className="h-4 w-4 text-info" /> Plan review</div>
        <p className="mt-2 text-[11.5px] leading-relaxed text-sec">Your plan will appear here. AURELIA selects the method, validates the columns against the dataset schema and explains every step before you approve it.</p>
        <div className="mt-4 space-y-2.5">
          {['Interpret the question locally', 'Map columns and choose a method', 'Show steps, assumptions and limits', 'Wait for your approval — nothing runs yet'].map((s, i) => (
            <div key={i} className="flex items-center gap-2.5 text-[11px] text-mut"><span className="grid h-5 w-5 shrink-0 place-items-center rounded-full border border-line bg-elevated text-[9.5px] font-semibold text-sec">{i + 1}</span>{s}</div>
          ))}
        </div>
      </div>
    </div>
  )
}

function StepsList({ steps, className, dim }: { steps: PlanAnalysisStep[]; className?: string; dim?: boolean }) {
  if (!steps?.length) return null
  return (
    <div className={className}>
      <div className="mb-2 text-[10px] font-semibold uppercase tracking-[0.1em] text-mut">Steps ({steps.length})</div>
      <ol className="space-y-1.5">
        {steps.map((step, i) => (
          <li key={step.step_id ?? i} className={cn('flex items-start gap-2.5 rounded-lg border border-line/65 bg-bg/25 px-3 py-2.5', dim && 'opacity-60')}>
            <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full border border-brand/25 bg-brand/10 text-[9.5px] font-semibold text-[#c7b3ff]">{i + 1}</span>
            <div className="min-w-0">
              <div className="text-[11.5px] leading-relaxed text-ink">{step.description}</div>
              <div className="mt-1 flex flex-wrap items-center gap-1.5">
                <code className="rounded border border-line/70 bg-surface px-1.5 py-0.5 text-[9.5px] text-mut">{step.operation.replace(/_/g, ' ')}</code>
                {step.columns?.length > 0 && step.columns.map((c) => <span key={c} className="rounded border border-line/70 bg-surface px-1.5 py-0.5 text-[9.5px] text-sec">{c}</span>)}
              </div>
            </div>
          </li>
        ))}
      </ol>
    </div>
  )
}
type PlanAnalysisStep = { step_id?: string; operation: string; columns: string[]; parameters?: Record<string, any>; description: string }

/* =================================== Plan editor =================================== */

function PlanEditor({ plan, profile, saving, onSave, onCancel }: { plan: AnalysisPlan; profile: DatasetProfile | null; saving: boolean; onSave: (overrides: Record<string, any>) => void; onCancel: () => void }) {
  const intent = plan.intent
  const numeric = profile?.numeric_columns ?? []
  const allCols = profile?.column_profiles.map((c) => c.name) ?? []
  const groupCols = Array.from(new Set([...(profile?.categorical_columns ?? []), ...allCols]))
  const initial = useMemo(() => ({
    target: typeof plan.target === 'string' ? plan.target : '',
    aggregation: plan.aggregation ?? '',
    group_by: plan.group_by ?? '',
    sort: plan.sort ?? 'desc',
    method: plan.method ?? '',
    alpha: plan.alpha != null ? String(plan.alpha) : '0.05',
    limit: plan.limit != null ? String(plan.limit) : '',
    horizon: plan.horizon != null ? String(plan.horizon) : '',
    n_clusters: plan.n_clusters != null ? String(plan.n_clusters) : '',
  }), [plan])
  const [values, setValues] = useState(initial)
  useEffect(() => setValues(initial), [initial])

  const set = (key: keyof typeof values, value: string) => setValues((v) => ({ ...v, [key]: value }))
  const showTarget = typeof plan.target === 'string' || plan.target === null
  const showAgg = ['group_aggregate', 'top_n', 'descriptive'].includes(intent ?? '') || !!plan.aggregation
  const showGroup = ['group_aggregate', 'top_n', 'hypothesis_test'].includes(intent ?? '') || !!plan.group_by
  const showLimit = ['group_aggregate', 'top_n'].includes(intent ?? '')
  const showSort = ['group_aggregate', 'top_n'].includes(intent ?? '')
  const showAlpha = ['hypothesis_test', 'regression', 'correlation'].includes(intent ?? '') || plan.alpha != null
  const methodOptions = intent === 'correlation' ? ['pearson', 'spearman', 'kendall'] : intent === 'hypothesis_test' ? ['welch_t', 'anova', 'mann_whitney', 'kruskal'] : intent === 'regression' ? ['ols', 'ridge', 'lasso'] : intent === 'outliers' ? ['iqr', 'mad', 'zscore', 'isolation'] : []
  const showMethod = methodOptions.length > 0 || !!plan.method
  const showHorizon = intent === 'forecast'
  const showClusters = intent === 'clustering'
  const aggOptions = intent === 'descriptive' ? ['summary', 'mean', 'sum', 'median', 'min', 'max', 'count', 'std', 'var'] : ['mean', 'sum', 'median', 'min', 'max', 'count']

  const submit = () => {
    const overrides: Record<string, any> = {}
    if (showTarget && values.target && values.target !== initial.target) overrides.target = values.target
    if (showAgg && values.aggregation && values.aggregation !== initial.aggregation) overrides.aggregation = values.aggregation
    if (showGroup) overrides.group_by = values.group_by || null
    if (showSort && values.sort !== initial.sort) overrides.sort = values.sort
    if (showMethod) {
      const m = values.method || methodOptions[0]
      if (m !== initial.method) overrides.method = m
    }
    if (showAlpha && values.alpha !== initial.alpha) overrides.alpha = Number(values.alpha)
    if (showLimit) {
      const lim = values.limit.trim() === '' ? null : Math.max(1, Math.min(50, Math.round(Number(values.limit))))
      if (String(lim ?? '') !== String(plan.limit ?? '')) { overrides.limit = lim; overrides.top_n = lim }
    }
    if (showHorizon) { const h = Math.max(1, Math.min(24, Math.round(Number(values.horizon) || 1))); if (h !== plan.horizon) overrides.horizon = h }
    if (showClusters) { const k = Math.max(2, Math.min(8, Math.round(Number(values.n_clusters) || 3))); if (k !== plan.n_clusters) overrides.n_clusters = k }
    if (showGroup && values.group_by === '' && initial.group_by) overrides.group_by = ''
    if (!showGroup) delete overrides.group_by
    if (showLimit || showSort) {
      if (values.sort !== initial.sort) overrides.sort = values.sort
    }
    if (!Object.keys(overrides).length) { onCancel(); return }
    onSave(overrides)
  }

  return (
    <div className="mt-4 rounded-xl border border-brand/25 bg-brand/[0.04] p-3.5">
      <div className="mb-3 flex items-center gap-2 text-xs font-semibold text-ink"><Pencil className="h-3.5 w-3.5 text-brand" /> Edit plan</div>
      <p className="mb-3 text-[11px] leading-relaxed text-sec">Changes create a new plan version and are revalidated against the dataset schema. Any previous result is discarded.</p>
      <div className="space-y-3">
        {showTarget && (
          <Field label="Target column">
            <select value={values.target} onChange={(e) => set('target', e.target.value)} className="h-9 w-full rounded-lg border border-line bg-bg/60 px-2.5 text-xs text-ink">
              {!values.target && <option value="">Select a column…</option>}
              {numeric.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </Field>
        )}
        {showAgg && (
          <Field label="Statistic">
            <select value={values.aggregation} onChange={(e) => set('aggregation', e.target.value)} className="h-9 w-full rounded-lg border border-line bg-bg/60 px-2.5 text-xs text-ink">
              {aggOptions.map((a) => <option key={a} value={a}>{a === 'summary' ? 'Summary statistics' : a}</option>)}
            </select>
          </Field>
        )}
        {showGroup && (
          <Field label="Group by">
            <select value={values.group_by} onChange={(e) => set('group_by', e.target.value)} className="h-9 w-full rounded-lg border border-line bg-bg/60 px-2.5 text-xs text-ink">
              <option value="">None</option>
              {groupCols.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </Field>
        )}
        <div className="grid grid-cols-2 gap-3">
          {showSort && (
            <Field label="Sort order">
              <select value={values.sort} onChange={(e) => set('sort', e.target.value)} className="h-9 w-full rounded-lg border border-line bg-bg/60 px-2.5 text-xs text-ink">
                <option value="desc">Highest first</option>
                <option value="asc">Lowest first</option>
              </select>
            </Field>
          )}
          {showLimit && (
            <Field label="Row limit (1–50)">
              <input type="number" min={1} max={50} value={values.limit} onChange={(e) => set('limit', e.target.value)} placeholder="All groups" className="h-9 w-full rounded-lg border border-line bg-bg/60 px-2.5 text-xs text-ink" />
            </Field>
          )}
          {showMethod && (
            <Field label="Method">
              <select value={values.method || methodOptions[0] || ''} onChange={(e) => set('method', e.target.value)} className="h-9 w-full rounded-lg border border-line bg-bg/60 px-2.5 text-xs text-ink">
                {(methodOptions.length ? methodOptions : [values.method]).filter(Boolean).map((m) => <option key={m} value={m}>{humanize(m)}</option>)}
              </select>
            </Field>
          )}
          {showAlpha && (
            <Field label="Significance level α">
              <select value={values.alpha} onChange={(e) => set('alpha', e.target.value)} className="h-9 w-full rounded-lg border border-line bg-bg/60 px-2.5 text-xs text-ink">
                <option value="0.01">0.01</option><option value="0.05">0.05</option><option value="0.10">0.10</option>
              </select>
            </Field>
          )}
          {showHorizon && (
            <Field label="Horizon (periods, 1–24)">
              <input type="number" min={1} max={24} value={values.horizon} onChange={(e) => set('horizon', e.target.value)} className="h-9 w-full rounded-lg border border-line bg-bg/60 px-2.5 text-xs text-ink" />
            </Field>
          )}
          {showClusters && (
            <Field label="Clusters (2–8)">
              <input type="number" min={2} max={8} value={values.n_clusters} onChange={(e) => set('n_clusters', e.target.value)} className="h-9 w-full rounded-lg border border-line bg-bg/60 px-2.5 text-xs text-ink" />
            </Field>
          )}
        </div>
      </div>
      <div className="mt-3 flex gap-2">
        <Button size="sm" className="flex-1" loading={saving} onClick={submit}><Check className="h-3.5 w-3.5" /> Save & revalidate</Button>
        <Button size="sm" variant="ghost" disabled={saving} onClick={onCancel}>Cancel</Button>
      </div>
    </div>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <label className="block"><span className="mb-1 block text-[10.5px] font-medium text-sec">{label}</span>{children}</label>
}

/* =================================== Result column =================================== */

function ResultColumn({ analysis, plan, result, resultLoading, resultError, onRetryResult, onNewChat, onOpenVerify, activeAnalysisId }: {
  analysis: Analysis | null; plan: AnalysisPlan | null; result: AnalysisResult | null; resultLoading: boolean; resultError: string | null; onRetryResult: () => void; onNewChat: () => void; onOpenVerify: () => void; activeAnalysisId: string | null
}) {
  const live = useLiveEvents(activeAnalysisId, analysis?.status ?? null)

  if (!activeAnalysisId || !analysis) return <ResultPlaceholder />
  if (analysis.status === 'planning') return <ProgressCard title="Planning the analysis" stage="planning" events={live.events} />
  if (analysis.status === 'awaiting_approval') {
    return (
      <Card className="overflow-hidden">
        <div className="flex flex-col items-center px-6 py-12 text-center">
          <div className="grid h-12 w-12 place-items-center rounded-2xl border border-warn/25 bg-warn/10 text-warn"><ClipboardCheck className="h-5 w-5" /></div>
          <h3 className="mt-4 text-base font-semibold text-ink">Review the plan before running</h3>
          <p className="mt-1.5 max-w-sm text-xs leading-relaxed text-sec">AURELIA has not calculated anything yet. Approve the plan in the middle panel to execute it in the sandbox and verify the result independently.</p>
          <div className="mt-6 grid w-full max-w-md gap-2 text-left">
            {[['1', 'Plan', 'Question mapped to a deterministic method', 'done'], ['2', 'Approve', 'You confirm the steps and assumptions', 'current'], ['3', 'Execute', 'Isolated worker computes the answer', 'todo'], ['4', 'Verify', 'Independent checks assign a trust label', 'todo']].map(([n, t, d, st]) => (
              <div key={n} className={cn('flex items-center gap-3 rounded-xl border px-3.5 py-2.5', st === 'done' ? 'border-ok/20 bg-ok/[0.04]' : st === 'current' ? 'border-warn/25 bg-warn/[0.05]' : 'border-line/70 bg-bg/20')}>
                <span className={cn('grid h-6 w-6 shrink-0 place-items-center rounded-full text-[10px] font-semibold', st === 'done' ? 'bg-ok/15 text-ok' : st === 'current' ? 'bg-warn/15 text-warn' : 'bg-elevated text-mut')}>{st === 'done' ? <Check className="h-3 w-3" /> : n}</span>
                <div><div className="text-xs font-medium text-ink">{t}</div><div className="text-[10.5px] text-mut">{d}</div></div>
              </div>
            ))}
          </div>
        </div>
      </Card>
    )
  }
  if (analysis.status === 'awaiting_clarification') {
    return (
      <Card><div className="flex flex-col items-center px-6 py-12 text-center"><div className="grid h-12 w-12 place-items-center rounded-2xl border border-info/25 bg-info/10 text-info"><HelpCircle className="h-5 w-5" /></div><h3 className="mt-4 text-base font-semibold text-ink">One quick clarification</h3><p className="mt-1.5 max-w-sm text-xs leading-relaxed text-sec">AURELIA will not guess a column. Answer the question in the middle panel and a complete plan will be prepared for your approval.</p></div></Card>
    )
  }
  if (analysis.status === 'approved' || analysis.status === 'executing') return <ProgressCard title="Running the analysis" stage={analysis.status} events={live.events} />
  if (analysis.status === 'verifying') return <ProgressCard title="Verifying the answer independently" stage="verifying" events={live.events} />
  if (analysis.status === 'cancelled') {
    return <EmptyState icon={<Square className="h-5 w-5" />} title="Analysis cancelled" message="No verified result was produced. You can ask a new question or reject the plan earlier next time." action={<Button variant="secondary" size="sm" onClick={onNewChat}><Plus className="h-3.5 w-3.5" /> Start a new analysis</Button>} className="min-h-[360px]" />
  }
  if (analysis.status === 'failed' && analysis.trust_label === 'cannot_answer' && !result) {
    return (
      <Card className="overflow-hidden">
        <div className="border-b border-bad/20 bg-bad/[0.045] px-5 py-4">
          <div className="flex flex-wrap items-center gap-2"><TrustBadge label="cannot_answer" size="lg" /><Badge tone="neutral">No number was guessed</Badge></div>
          <h3 className="mt-3 text-lg font-semibold tracking-[-0.02em] text-ink">{analysis.error ? 'This question is outside what the dataset can answer' : 'AURELIA cannot answer this question'}</h3>
        </div>
        <div className="space-y-4 px-5 py-5">
          <p className="text-[13px] leading-relaxed text-sec">{analysis.error || 'The request could not be mapped to a supported, deterministic analysis on the active dataset.'}</p>
          <div className="rounded-xl border border-line bg-bg/35 p-4 text-[12px] leading-relaxed text-sec">
            <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-ink"><Lightbulb className="h-3.5 w-3.5 text-brand" /> What you can try instead</div>
            <ul className="list-disc space-y-1 pl-4 text-[11.5px] text-sec">
              <li>Name a numeric column and, if relevant, a group column (for example: “average sales by region”).</li>
              <li>Ask about the active dataset only — AURELIA does not use live external data or general world knowledge.</li>
              <li>Choose from supported tasks: summaries, group comparisons, correlation, regression, forecasting, outliers, missing values and clustering.</li>
            </ul>
          </div>
          <Button onClick={onNewChat}><Plus className="h-4 w-4" /> Ask a new question</Button>
        </div>
      </Card>
    )
  }
  if (analysis.status === 'failed') {
    return (
      <Card>
        <div className="flex flex-col items-center px-6 py-12 text-center">
          <div className="grid h-12 w-12 place-items-center rounded-2xl border border-bad/25 bg-bad/10 text-bad"><XCircle className="h-5 w-5" /></div>
          <h3 className="mt-4 text-base font-semibold text-ink">Execution failed — no answer was produced</h3>
          <p className="mt-1.5 max-w-md text-xs leading-relaxed text-sec">{analysis.error || 'The analytics worker stopped before producing a result. No numbers were invented.'}</p>
          <div className="mt-4 flex flex-wrap justify-center gap-2">
            <Button variant="secondary" size="sm" onClick={onOpenVerify}><ShieldCheck className="h-3.5 w-3.5" /> View verification</Button>
            <Button variant="secondary" size="sm" onClick={onNewChat}><Plus className="h-3.5 w-3.5" /> New analysis</Button>
          </div>
        </div>
      </Card>
    )
  }
  if (resultLoading) return <LoadingBlock label="Loading verified result…" className="min-h-[360px]" />
  if (resultError) return <ErrorBlock title="Result could not be loaded" message={resultError} onRetry={onRetryResult} className="min-h-[360px]" />
  if (!result) return <ResultPlaceholder />
  return <ResultPanel result={result} onNewChat={onNewChat} onOpenVerify={onOpenVerify} />
}

function ResultPlaceholder() {
  return (
    <Card className="overflow-hidden">
      <div className="grid-lines flex flex-col items-center px-6 py-14 text-center">
        <div className="grid h-12 w-12 place-items-center rounded-2xl border border-line bg-elevated text-brand"><ShieldCheck className="h-5 w-5" /></div>
        <h3 className="mt-4 text-base font-semibold text-ink">Verified answers appear here</h3>
        <p className="mt-1.5 max-w-sm text-xs leading-relaxed text-sec">After you approve the plan, AURELIA computes the answer in an isolated worker and checks it independently. The result shows its trust label, evidence and code.</p>
        <div className="mt-6 flex flex-wrap justify-center gap-2 text-[10.5px] text-mut">
          <span className="rounded-full border border-line bg-surface/70 px-2.5 py-1">DuckDB recomputation</span>
          <span className="rounded-full border border-line bg-surface/70 px-2.5 py-1">Invariant checks</span>
          <span className="rounded-full border border-line bg-surface/70 px-2.5 py-1">Assumption diagnostics</span>
          <span className="rounded-full border border-line bg-surface/70 px-2.5 py-1">Deterministic trust policy</span>
        </div>
      </div>
    </Card>
  )
}

/* =================================== Live SSE events =================================== */

interface LiveEvent { event: string; data: any; at: number }

function useLiveEvents(analysisId: string | null, status: string | null) {
  const [events, setEvents] = useState<LiveEvent[]>([])
  const queryClient = useQueryClient()
  const streamActive = !!analysisId && !!status && ['executing', 'verifying', 'approved', 'planning'].includes(status)

  useEffect(() => { setEvents([]) }, [analysisId])

  useEffect(() => {
    if (!analysisId || !streamActive) return
    if (typeof EventSource === 'undefined') return
    const es = new EventSource(api.eventsUrl(analysisId, 0))
    const types = ['analysis.started', 'planning.started', 'planning.completed', 'approval.required', 'clarification.required', 'execution.started', 'execution.completed', 'statistics.completed', 'verification.started', 'verification.check', 'verification.completed', 'explanation.completed', 'analysis.completed', 'analysis.failed', 'analysis.cancelled']
    let closed = false
    const close = () => { if (!closed) { closed = true; es.close() } }
    const handle = (event: MessageEvent) => {
      const name = (event as any).type as string
      let data: any = null
      try { data = JSON.parse(event.data) } catch { data = event.data }
      if (name === 'verification.check') {
        setEvents((prev) => [...prev.slice(-39), { event: name, data, at: Date.now() }])
      } else {
        setEvents((prev) => [...prev.slice(-39), { event: name, data, at: Date.now() }])
      }
      if (name === 'verification.completed') {
        queryClient.invalidateQueries({ queryKey: ['analysis', analysisId] })
      }
      if (['analysis.completed', 'analysis.failed', 'analysis.cancelled'].includes(name)) {
        queryClient.invalidateQueries({ queryKey: ['analysis', analysisId] })
        queryClient.invalidateQueries({ queryKey: ['sessions'] })
        window.setTimeout(() => close(), 120)
      }
    }
    types.forEach((t) => es.addEventListener(t, handle as any))
    es.onerror = () => { if (es.readyState === EventSource.CLOSED) close() }
    return () => { closed = true; es.close() }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [analysisId, streamActive])

  return { events }
}

function eventSummary(ev: LiveEvent): string {
  const d = ev.data || {}
  switch (ev.event) {
    case 'analysis.started': return 'Analysis started'
    case 'planning.started': return d.clarification ? 'Re-planning with your clarification' : 'Interpreting the question with the local model'
    case 'planning.completed': return d.needs_clarification ? 'Plan needs clarification' : `Plan prepared${d.intent ? ` · ${humanize(d.intent)}` : ''}`
    case 'approval.required': return 'Waiting for plan approval'
    case 'clarification.required': return 'Clarification requested'
    case 'execution.started': return 'Sandbox worker started'
    case 'statistics.completed': return `Statistics computed${d.intent ? ` · ${humanize(d.intent)}` : ''}`
    case 'execution.completed': return `Sandbox finished${d.duration_ms ? ` in ${formatNumber(d.duration_ms / 1000, 2)} s` : ''}`
    case 'verification.started': return 'Independent recomputation started'
    case 'verification.check': return `${d.name || humanize(d.category || 'Check')} — ${humanize(d.status || '')}`
    case 'verification.completed': return `Verification complete · trust: ${humanize(d.trust_label || '')}`
    case 'explanation.completed': return 'Explanation composed'
    case 'analysis.completed': return `Analysis complete · ${humanize(d.trust_label || '')}`
    case 'analysis.failed': return `Analysis failed${d.error ? ` · ${String(d.error).slice(0, 110)}` : ''}`
    case 'analysis.cancelled': return 'Analysis cancelled'
    default: return humanize(ev.event)
  }
}

function ProgressCard({ title, stage, events }: { title: string; stage: string; events: LiveEvent[] }) {
  const steps = [
    { key: 'plan', label: 'Plan', active: false },
    { key: 'execute', label: 'Execute in sandbox', active: stage === 'executing' || stage === 'approved' },
    { key: 'verify', label: 'Independent verification', active: stage === 'verifying' },
    { key: 'explain', label: 'Trust label & explanation', active: false },
  ]
  const visible = events.filter((e) => e.event !== 'verification.check').slice(-8)
  const checks = events.filter((e) => e.event === 'verification.check')
  return (
    <Card className="overflow-hidden">
      <div className="border-b border-line px-5 py-4">
        <div className="flex items-center gap-3">
          <span className="relative grid h-9 w-9 place-items-center rounded-xl bg-brand/10 text-brand"><Loader2 className="h-4.5 w-4.5 animate-spin" /><span className="absolute inset-0 rounded-xl bg-brand/20 blur-md" /></span>
          <div><div className="text-sm font-semibold text-ink">{title}</div><div className="mt-0.5 text-[11.5px] text-sec">This usually takes a few seconds. You can keep this tab open — live events stream in below.</div></div>
        </div>
      </div>
      <div className="px-5 py-4">
        <div className="grid gap-2 sm:grid-cols-4">
          {steps.map((s, i) => (
            <div key={s.key} className={cn('rounded-lg border px-3 py-2.5', s.active ? 'border-brand/35 bg-brand/[0.08]' : 'border-line/65 bg-bg/25')}>
              <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.07em] text-mut"><span className={cn('grid h-4 w-4 place-items-center rounded-full border text-[8.5px]', s.active ? 'border-brand/50 bg-brand/20 text-[#d7caff]' : 'border-line text-mut')}>{s.active ? <Loader2 className="h-2.5 w-2.5 animate-spin" /> : i + 1}</span>{s.label}</div>
              <div className="mt-1 text-[11px] text-sec">{s.active ? 'In progress' : i === 0 ? 'Done' : 'Queued'}</div>
            </div>
          ))}
        </div>
        <div className="mt-4">
          <div className="mb-2 flex items-center justify-between"><span className="text-[10px] font-semibold uppercase tracking-[0.1em] text-mut">Live execution stream</span><span className="inline-flex items-center gap-1.5 text-[10px] text-info"><span className="h-1.5 w-1.5 animate-soft-pulse rounded-full bg-info" /> SSE connected</span></div>
          <div className="scrollbar-thin max-h-[290px] space-y-1 overflow-y-auto rounded-xl border border-line/70 bg-[#0d0c15] p-3 font-mono text-[10.5px]">
            {visible.length === 0 && <div className="py-3 text-center text-mut">Waiting for worker events…</div>}
            {visible.map((ev, i) => (
              <div key={i} className="flex items-start gap-2 py-0.5">
                <Clock className="mt-0.5 h-3 w-3 shrink-0 text-mut/70" />
                <span className="w-[58px] shrink-0 text-mut/70">{new Date(ev.at).toLocaleTimeString([], { hour12: false, minute: '2-digit', second: '2-digit' })}</span>
                <span className={cn(ev.event === 'analysis.failed' ? 'text-bad' : ev.event === 'verification.completed' || ev.event === 'analysis.completed' ? 'text-ok' : 'text-sec')}>{eventSummary(ev)}</span>
              </div>
            ))}
            {checks.length > 0 && <div className="mt-1 border-t border-line/50 pt-1.5 text-mut">… plus {checks.length} verification check event{checks.length === 1 ? '' : 's'} streamed</div>}
          </div>
        </div>
      </div>
    </Card>
  )
}

/* =================================== Result panel =================================== */

type ResultTab = 'results' | 'verification' | 'explanation' | 'code'

function ResultPanel({ result, onNewChat, onOpenVerify }: { result: AnalysisResult; onNewChat: () => void; onOpenVerify: () => void }) {
  const [tab, setTab] = useState<ResultTab>('results')
  const [artifactKind, setArtifactKind] = useState<'python' | 'sql'>('python')
  const worker = result.result
  const ver = result.verification
  const expl = result.explanation
  useEffect(() => { setTab('results'); setArtifactKind('python') }, [result.analysis_id])

  const problems = (ver?.checks ?? []).filter((c) => c.status === 'failed' || c.status === 'warning')
  const metrics = useMemo(() => {
    const primaryKeys = new Set(Object.keys(worker.primary_values ?? {}))
    const entries = Object.entries(worker.metrics ?? {}).filter(([, v]) => v !== null && v !== undefined && ['number', 'string'].includes(typeof v))
    const seen = new Set<string>()
    return entries.filter(([k, v]) => {
      if (typeof v === 'boolean') return false
      const base = k.split('::')[0]
      if (['n_rows', 'n_total', 'n_used', 'rows_used', 'rows_total', 'missing_cells', 'total_cells', 'duplicate_rows', 'n_observations', 'holdout_slots', 'training_rows', 'test_rows'].includes(base)) return false
      if (seen.has(k)) return false
      seen.add(k)
      return true
    }).slice(0, 8)
  }, [worker.metrics, worker.primary_values])

  const copy = async () => {
    const text = [result.headline, result.summary, `Trust: ${humanize(result.trust_label)}`].filter(Boolean).join('\n\n')
    try { await navigator.clipboard.writeText(text); toast.success('Answer copied', 'The headline and summary are on your clipboard.') } catch { toast.error('Could not copy', 'Your browser blocked clipboard access.') }
  }

  const hasPython = result.artifacts?.some((a) => a.kind === 'python')
  const hasSql = result.artifacts?.some((a) => a.kind === 'sql')
  const artifact = result.artifacts?.find((a) => a.kind === artifactKind) ?? result.artifacts?.[0]

  return (
    <div className="space-y-4">
      {/* Answer header */}
      <Card className={cn('relative overflow-hidden', result.trust_label === 'warning' && 'border-warn/25', result.trust_label === 'cannot_answer' && 'border-bad/25', result.trust_label === 'verified' && 'border-ok/20')}>
        <div className={cn('absolute inset-x-0 top-0 h-[2px]', result.trust_label === 'verified' ? 'bg-gradient-to-r from-transparent via-ok/80 to-transparent' : result.trust_label === 'warning' ? 'bg-gradient-to-r from-transparent via-warn/80 to-transparent' : 'bg-gradient-to-r from-transparent via-bad/80 to-transparent')} />
        <div className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <TrustBadge label={result.trust_label} size="lg" />
              <Badge tone="neutral" className="capitalize">{humanize(result.intent)}</Badge>
              <span className="text-[10.5px] text-mut">analysis {result.analysis_id}</span>
            </div>
            <div className="flex items-center gap-1.5">
              <Button variant="ghost" size="sm" onClick={copy} className="h-8 px-2 text-sec" title="Copy answer"><Copy className="h-3.5 w-3.5" /> Copy</Button>
              <Button variant="ghost" size="sm" onClick={onNewChat} className="h-8 px-2 text-sec" title="Start a new analysis"><Plus className="h-3.5 w-3.5" /> New</Button>
            </div>
          </div>

          <div className="mt-4">
            {result.headline_label && <div className="text-[10px] font-semibold uppercase tracking-[0.12em] text-mut">{result.headline_label}</div>}
            <div className={cn('mt-1 break-words text-[26px] font-semibold leading-[1.15] tracking-[-0.03em] sm:text-[30px]', result.trust_label === 'cannot_answer' ? 'text-bad' : result.trust_label === 'warning' ? 'text-ink' : 'text-ink')}>{result.headline || '—'}</div>
            {result.summary && result.summary !== result.headline && <p className="mt-2.5 text-[13px] leading-relaxed text-sec">{result.summary}</p>}
          </div>

          {problems.length > 0 && (
            <div className={cn('mt-4 rounded-xl border p-3.5', result.trust_label === 'cannot_answer' ? 'border-bad/25 bg-bad/[0.05]' : 'border-warn/20 bg-warn/[0.045]')}>
              <div className={cn('flex items-center gap-1.5 text-[11px] font-semibold', result.trust_label === 'cannot_answer' ? 'text-bad' : 'text-warn')}>
                {result.trust_label === 'cannot_answer' ? <XCircle className="h-3.5 w-3.5" /> : <AlertTriangle className="h-3.5 w-3.5" />}
                {result.trust_label === 'cannot_answer' ? 'Why this answer is not verified' : 'Why this answer carries a warning'}
              </div>
              <ul className="mt-2 space-y-1.5">
                {problems.slice(0, 4).map((c) => (
                  <li key={c.check_id} className="text-[11.5px] leading-relaxed text-sec"><span className="font-medium text-ink">{c.name}:</span> {c.reason}</li>
                ))}
              </ul>
              {problems.length > 4 && <div className="mt-1.5 text-[11px] text-mut">+ {problems.length - 4} more in the verification tab.</div>}
            </div>
          )}

          <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line/70 pt-3 text-[10.5px] text-mut">
            <span className="inline-flex items-center gap-1"><ShieldCheck className="h-3 w-3" /> {ver ? `${ver.summary.passed}/${ver.summary.total_checks - ver.summary.not_applicable} required checks passed` : 'Verification report'}</span>
            <span className="inline-flex items-center gap-1"><Clock className="h-3 w-3" /> {formatNumber(result.execution.duration_ms / 1000, 2)} s execution</span>
            <span className="inline-flex items-center gap-1"><Terminal className="h-3 w-3" /> isolated worker</span>
            <span>Policy {ver?.policy_version ?? '—'}</span>
          </div>
        </div>
      </Card>

      {/* Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Segmented
          value={tab} onChange={setTab}
          options={[
            { value: 'results', label: <><BarChart3 className="h-3.5 w-3.5" /> Results</> },
            { value: 'verification', label: <><ShieldCheck className="h-3.5 w-3.5" /> Verification</>, count: ver?.checks.length },
            { value: 'explanation', label: <><BookOpen className="h-3.5 w-3.5" /> Explanation</> },
            { value: 'code', label: <><Code2 className="h-3.5 w-3.5" /> Code</> },
          ]}
        />
        {tab === 'verification' && <Button variant="ghost" size="sm" onClick={onOpenVerify} className="text-brand">Open in Verify <ArrowRight className="h-3.5 w-3.5" /></Button>}
      </div>

      {/* Results tab */}
      {tab === 'results' && (
        <div className="space-y-4">
          {metrics.length > 0 && (
            <div className="grid grid-cols-2 gap-2.5 2xl:grid-cols-4">
              {metrics.map(([k, v]) => (
                <div key={k} className="rounded-xl border border-line bg-surface px-3.5 py-3">
                  <div className="truncate text-[10px] font-semibold uppercase tracking-[0.07em] text-mut" title={metricLabel(k)}>{metricLabel(k)}</div>
                  <div className="mt-1 truncate text-[16px] font-semibold tabular text-ink" title={metricValue(k, v)}>{metricValue(k, v)}</div>
                </div>
              ))}
            </div>
          )}

          {worker.charts?.length === 0 && worker.tables?.length === 0 && (
            <Card><div className="flex items-center gap-2.5 px-4 py-3.5 text-xs text-sec"><Info className="h-4 w-4 shrink-0 text-brand" /> This analysis returns headline values only — there is no chart or table for it.</div></Card>
          )}

          {worker.charts?.map((chart) => (
            <Card key={chart.id}>
              <CardHeader title={chart.title} subtitle={chart.description} icon={<BarChart3 className="h-4 w-4" />} />
              <div className="px-2 pb-3 sm:px-3">
                <ChartViewer chart={chart} height={chart.type === 'line' ? 340 : chart.type === 'heatmap' ? Math.max(280, 80 + (chart.data?.y?.length ?? 4) * 32) : 310} />
              </div>
            </Card>
          ))}

          {worker.tables?.map((table) => (
            <Card key={table.id} className="overflow-hidden">
              <CardHeader title={table.title} subtitle={`${table.rows.length.toLocaleString()} row${table.rows.length === 1 ? '' : 's'} returned`} icon={<Table2 className="h-4 w-4" />} />
              <div className="px-4 pb-4">
                <SimpleTable columns={table.columns.map((c) => ({ key: c, label: c.replace(/_/g, ' ') }))} rows={table.rows} maxHeight={360} />
              </div>
            </Card>
          ))}

          {worker.warnings?.length > 0 && (
            <Card><div className="p-4"><div className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold text-warn"><AlertTriangle className="h-3.5 w-3.5" /> Worker notes</div><ul className="list-disc space-y-1 pl-4 text-[11.5px] leading-relaxed text-sec">{worker.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul></div></Card>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-surface/60 px-4 py-3 text-[11px] text-mut">
            <span>Trust labels come from deterministic backend logic, not from the language model.</span>
            <button onClick={onOpenVerify} className="inline-flex items-center gap-1 font-medium text-brand transition hover:text-[#b9a2ff]">See all {ver?.checks.length ?? 0} checks and evidence <ArrowRight className="h-3 w-3" /></button>
          </div>
        </div>
      )}

      {/* Verification tab */}
      {tab === 'verification' && (
        <div className="space-y-3">
          {!ver ? <EmptyState title="No verification report" message="This analysis did not produce a verification report." /> : (
            <>
              <Card>
                <div className="flex flex-col gap-4 p-4 sm:flex-row sm:items-center sm:justify-between">
                  <div className="flex items-center gap-3">
                    <TrustBadge label={ver.trust_label} size="lg" />
                    <div><div className="text-xs font-semibold text-ink">Policy {ver.policy_version}</div><div className="mt-0.5 text-[11px] text-mut">{ver.engine || 'Deterministic verification engine'}</div></div>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Badge tone="ok">{ver.summary.passed} passed</Badge>
                    <Badge tone="warn">{ver.checks.filter((c) => c.status === 'warning').length} warning</Badge>
                    <Badge tone="bad">{ver.summary.failed} failed</Badge>
                    <Badge tone="neutral">{ver.summary.not_applicable} n/a</Badge>
                  </div>
                </div>
                {ver.explanation && <div className="mx-4 mb-4 rounded-lg border border-line/70 bg-bg/35 px-3.5 py-2.5 text-[11.5px] leading-relaxed text-sec">{ver.explanation}</div>}
              </Card>
              {ver.checks.map((check) => <CheckItem key={check.check_id} check={check} />)}
              <Button variant="secondary" className="w-full" onClick={onOpenVerify}><ShieldCheck className="h-4 w-4" /> Open full verification workspace <ArrowRight className="h-4 w-4" /></Button>
            </>
          )}
        </div>
      )}

      {/* Explanation tab */}
      {tab === 'explanation' && (
        <div className="space-y-4">
          <Card>
            <CardHeader title="How to read this answer" icon={<BookOpen className="h-4 w-4" />} />
            <div className="space-y-3 px-5 pb-5">
              {expl?.method && <div className="rounded-lg border border-line/70 bg-bg/35 px-3.5 py-2.5 text-[12px] leading-relaxed text-sec"><span className="font-medium text-ink">Method.</span> {expl.method}</div>}
              {expl?.trust_explanation && <div className="rounded-lg border border-line/70 bg-bg/35 px-3.5 py-2.5 text-[12px] leading-relaxed text-sec"><span className="font-medium text-ink">Trust.</span> {expl.trust_explanation}</div>}
              {expl?.how_to_read?.length > 0 && <ul className="list-disc space-y-1.5 pl-4 text-[12px] leading-relaxed text-sec marker:text-mut/70">{expl.how_to_read.map((h, i) => <li key={i}>{h}</li>)}</ul>}
            </div>
          </Card>
          {expl?.claims?.length > 0 && (
            <Card>
              <CardHeader title="Numeric claims" subtitle="Each claim is checked against the worker output during verification" icon={<ClipboardCheck className="h-4 w-4" />} />
              <div className="space-y-1.5 px-5 pb-5">
                {expl.claims.map((c, i) => <div key={i} className="rounded-lg border border-line/70 bg-bg/30 px-3 py-2 text-[11.5px] leading-relaxed text-sec">{c.text}</div>)}
              </div>
            </Card>
          )}
          {expl?.assumptions?.length > 0 && (
            <Card>
              <CardHeader title="Assumptions" icon={<Info className="h-4 w-4" />} />
              <ul className="list-disc space-y-1.5 px-8 pb-5 text-[12px] leading-relaxed text-sec marker:text-mut/70">{expl.assumptions.map((a, i) => <li key={i}>{a}</li>)}</ul>
            </Card>
          )}
          {expl?.limitations?.length > 0 && (
            <Card>
              <CardHeader title="Limitations" icon={<AlertTriangle className="h-4 w-4" />} />
              <ul className="list-disc space-y-1.5 px-8 pb-5 text-[12px] leading-relaxed text-sec marker:text-mut/70">{expl.limitations.map((a, i) => <li key={i}>{a}</li>)}</ul>
            </Card>
          )}
          {!expl && <EmptyState title="No explanation available" message="This result did not include a generated explanation." />}
        </div>
      )}

      {/* Code tab */}
      {tab === 'code' && (
        <div className="space-y-3">
          <Card>
            <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
              <div><div className="text-xs font-semibold text-ink">Reproducible artifacts</div><div className="mt-0.5 text-[11px] text-mut">Read-only code generated for this run. The viewer is bundled locally — no network request.</div></div>
              <div className="flex gap-1.5">
                {hasPython && <Button size="sm" variant={artifactKind === 'python' ? 'primary' : 'secondary'} onClick={() => setArtifactKind('python')}><FileCode2 className="h-3.5 w-3.5" /> Python worker</Button>}
                {hasSql && <Button size="sm" variant={artifactKind === 'sql' ? 'primary' : 'secondary'} onClick={() => setArtifactKind('sql')}><Database className="h-3.5 w-3.5" /> Independent SQL</Button>}
              </div>
            </div>
          </Card>
          {artifact ? (
            <Suspense fallback={<LoadingBlock label="Loading local code viewer…" />}>
              <CodeViewer code={artifact.content} language={artifact.kind === 'sql' ? 'sql' : 'python'} height={480} />
            </Suspense>
          ) : <EmptyState icon={<Code2 className="h-5 w-5" />} title="No code artifacts" message="This run did not store Python or SQL artifacts." />}
          <p className="flex items-start gap-2 text-[11px] leading-relaxed text-mut"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0" /> The Python worker computes the answer. The SQL artifact is generated for independent verification where the method supports SQL recomputation.</p>
        </div>
      )}
    </div>
  )
}
