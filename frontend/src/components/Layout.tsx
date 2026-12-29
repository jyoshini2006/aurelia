import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  Activity, AlertTriangle, Bell, CheckCircle2, Clock, Cpu, Database, FlaskConical, HardDrive, Info, LockKeyhole, Map as MapIcon,
  MessageSquare, MessageSquareText, PanelLeftClose, PanelLeftOpen, Plus, Radio, Settings, ShieldCheck, Sparkles, SquarePen, UserRound, X, XCircle,
} from 'lucide-react'
import { api } from '../lib/api'
import { cn, formatNumber, humanize, timeAgo, truncate } from '../lib/format'
import { useAppStore, useToastStore } from '../state/store'
import { Badge, Button, KeyValue, Modal, Spinner } from './ui'

const NAV = [
  { tab: 'data', to: '/data', label: 'Data', icon: Database, caption: 'Datasets & quality' },
  { tab: 'ask', to: '/ask', label: 'Ask', icon: MessageSquareText, caption: 'Plan, run, explain' },
  { tab: 'verify', to: '/verify', label: 'Verify', icon: ShieldCheck, caption: 'Checks & evidence' },
  { tab: 'traffic', to: '/traffic', label: 'Traffic', icon: MapIcon, caption: 'Sensors & forecast' },
  { tab: 'evaluate', to: '/evaluate', label: 'Evaluate', icon: FlaskConical, caption: 'Benchmark & trust' },
] as const

const PAGE_META: Record<string, { title: string; subtitle: string }> = {
  data: { title: 'Data workspace', subtitle: 'Explore, profile and clean your active dataset.' },
  ask: { title: 'Ask AURELIA', subtitle: 'Plain-language questions. Reviewed plans. Verified answers.' },
  verify: { title: 'Verification', subtitle: 'Independent checks and evidence behind every answer.' },
  traffic: { title: 'Traffic monitor', subtitle: 'Simulated sensor observations and short-horizon forecasts.' },
  evaluate: { title: 'Evaluation lab', subtitle: 'A reproducible benchmark of answer accuracy and trust calibration.' },
}

export default function Layout() {
  const location = useLocation()
  const navigate = useNavigate()
  const activeTab = location.pathname.split('/')[1] || 'data'
  const meta = PAGE_META[activeTab] ?? PAGE_META.data

  const { activeDatasetId, activeSessionId, sidebarCollapsed, toggleSidebar, setActiveDatasetId, setActiveSessionId, setActiveAnalysisId, startNewChat, resetWorkspace } = useAppStore()
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [notificationsOpen, setNotificationsOpen] = useState(false)

  const statusQuery = useQuery({ queryKey: ['system', 'status'], queryFn: api.status, refetchInterval: 60_000 })
  const datasetsQuery = useQuery({ queryKey: ['datasets', 'all'], queryFn: () => api.listDatasets(1, 100) })
  const sessionsQuery = useQuery({ queryKey: ['sessions', 'sidebar'], queryFn: () => api.listSessions(1, 8) })

  const dataset = datasetsQuery.data?.items.find((d) => d.dataset_id === activeDatasetId)
  const status = statusQuery.data
  const online = !!status && status.status === 'ok'

  const openSession = (sessionId: string) => {
    const session = sessionsQuery.data?.items.find((s) => s.session_id === sessionId)
    if (session?.dataset_id) setActiveDatasetId(session.dataset_id)
    setActiveSessionId(sessionId)
    setActiveAnalysisId(null)
    navigate('/ask')
  }

  const newChat = () => {
    startNewChat()
    navigate('/ask')
  }

  useEffect(() => {
    document.title = `${meta.title} · AURELIA`
  }, [meta.title])

  return (
    <div className="flex min-h-screen w-full">
      {/* Desktop / tablet sidebar */}
      <aside
        className={cn(
          'sticky top-0 z-30 hidden h-screen shrink-0 flex-col border-r border-line bg-sidebar/95 backdrop-blur md:flex',
          sidebarCollapsed ? 'w-[68px]' : 'w-[68px] lg:w-[248px]',
        )}
        aria-label="Primary navigation"
      >
        <div className={cn('flex h-16 items-center gap-2.5 px-4', sidebarCollapsed ? 'lg:justify-center lg:px-2' : '')}>
          <div className="grid h-9 w-9 shrink-0 place-items-center rounded-[10px] bg-gradient-to-br from-[#b49cff] via-brand to-[#5b3bc4] shadow-[0_8px_24px_-8px_rgba(152,117,245,0.8)]">
            <Sparkles className="h-4.5 w-4.5 text-white" strokeWidth={2.2} />
          </div>
          <div className={cn('min-w-0 flex-1 overflow-hidden', sidebarCollapsed ? 'hidden' : 'hidden lg:block')}>
            <div className="text-[15px] font-bold leading-none tracking-[0.16em] text-ink">AURELIA</div>
            <div className="mt-1 text-[9.5px] font-medium uppercase tracking-[0.18em] text-mut">Data intelligence</div>
          </div>
          <button
            onClick={toggleSidebar}
            className={cn('hidden h-7 w-7 shrink-0 items-center justify-center rounded-md text-mut transition hover:bg-elevated hover:text-ink lg:flex', sidebarCollapsed && 'lg:hidden')}
            aria-label="Collapse sidebar"
            title="Collapse sidebar"
          >
            <PanelLeftClose className="h-4 w-4" />
          </button>
        </div>

        {sidebarCollapsed && (
          <button onClick={toggleSidebar} className="mx-auto mb-2 hidden h-8 w-8 items-center justify-center rounded-lg text-mut transition hover:bg-elevated hover:text-ink lg:flex" aria-label="Expand sidebar" title="Expand sidebar">
            <PanelLeftOpen className="h-4 w-4" />
          </button>
        )}

        {/* Active dataset mini card */}
        <div className={cn('px-3 pb-3', sidebarCollapsed && 'lg:px-2')}>
          <button
            onClick={() => navigate('/data')}
            title={dataset ? `${dataset.name} · ${formatNumber(dataset.rows, 0)} rows` : 'Open data workspace'}
            className={cn(
              'group flex w-full items-center gap-2.5 rounded-[10px] border border-line/80 bg-surface/80 px-2.5 py-2 text-left transition hover:border-brand/35 hover:bg-elevated',
              sidebarCollapsed && 'lg:justify-center lg:px-0',
            )}
          >
            <span className="relative grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-brandm/70 text-[#cdbdff]">
              <Database className="h-4 w-4" />
              <span className={cn('absolute -bottom-0.5 -right-0.5 h-2.5 w-2.5 rounded-full border-2 border-sidebar', dataset ? 'bg-ok' : 'bg-mut')} />
            </span>
            <span className={cn('min-w-0 flex-1', sidebarCollapsed ? 'hidden' : 'hidden lg:block')}>
              <span className="block truncate text-xs font-semibold text-ink">{dataset?.name ?? 'No dataset yet'}</span>
              <span className="mt-0.5 block truncate text-[10px] text-mut">
                {dataset ? `${formatNumber(dataset.rows, 0)} rows · ${dataset.columns} cols` : 'Load a sample to begin'}
              </span>
            </span>
          </button>
        </div>

        <div className={cn('px-5 pb-1.5 text-[9.5px] font-semibold uppercase tracking-[0.16em] text-mut', sidebarCollapsed && 'hidden')}>Workspace</div>
        <nav className="flex flex-col gap-1 px-3" aria-label="Workspace sections">
          {NAV.map((item) => {
            const Icon = item.icon
            const active = activeTab === item.tab
            return (
              <NavLink
                key={item.tab}
                to={item.to}
                title={item.label}
                className={cn(
                  'group relative flex h-10 items-center gap-3 rounded-[10px] px-3 text-sm transition-all',
                  sidebarCollapsed && 'lg:justify-center lg:px-0',
                  active ? 'border border-brand/20 bg-gradient-to-r from-brand/20 to-brand/[0.04] font-medium text-[#e7deff]' : 'border border-transparent text-sec hover:bg-elevated/70 hover:text-ink',
                )}
              >
                {active && <span className="absolute left-0 top-1/2 h-5 w-[2.5px] -translate-y-1/2 rounded-r-full bg-brand" />}
                <Icon className={cn('h-[17px] w-[17px] shrink-0', active ? 'text-[#b9a2ff]' : 'text-mut group-hover:text-sec')} strokeWidth={1.9} />
                <span className={cn('min-w-0 flex-1 truncate', sidebarCollapsed ? 'hidden' : 'hidden lg:block')}>{item.label}</span>
                {item.tab === 'traffic' && <span className={cn('h-1.5 w-1.5 rounded-full bg-info', sidebarCollapsed ? 'hidden' : 'hidden lg:block')} aria-hidden />}
              </NavLink>
            )
          })}
        </nav>

        <div className={cn('mt-6 flex items-center justify-between px-5 pb-2', sidebarCollapsed && 'hidden')}>
          <span className="text-[9.5px] font-semibold uppercase tracking-[0.16em] text-mut">Recent analyses</span>
          <button onClick={newChat} className="grid h-6 w-6 place-items-center rounded-md text-mut transition hover:bg-elevated hover:text-ink" title="Start a new analysis" aria-label="Start a new analysis">
            <Plus className="h-3.5 w-3.5" />
          </button>
        </div>
        <div className={cn('scrollbar-thin min-h-0 flex-1 overflow-y-auto px-3 pb-2', sidebarCollapsed && 'hidden')}>
          {sessionsQuery.isLoading ? (
            <div className="flex items-center gap-2 px-2 py-2 text-[11px] text-mut"><Spinner className="h-3 w-3" /> Loading history…</div>
          ) : (sessionsQuery.data?.items ?? []).length === 0 ? (
            <button onClick={newChat} className="flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left text-[11px] text-mut transition hover:bg-elevated hover:text-sec">
              <MessageSquare className="h-3.5 w-3.5" /> No analyses yet. Ask your first question.
            </button>
          ) : (
            (sessionsQuery.data?.items ?? []).map((s) => (
              <button
                key={s.session_id}
                onClick={() => openSession(s.session_id)}
                className={cn(
                  'group mb-0.5 flex w-full items-start gap-2 rounded-lg px-2 py-1.5 text-left transition',
                  activeSessionId === s.session_id ? 'bg-elevated text-ink' : 'text-sec hover:bg-elevated/60 hover:text-ink',
                )}
                title={s.title}
              >
                <MessageSquare className={cn('mt-0.5 h-3.5 w-3.5 shrink-0', activeSessionId === s.session_id ? 'text-brand' : 'text-mut')} />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[11.5px] leading-snug">{truncate(s.title || 'Untitled analysis', 34)}</span>
                  <span className="mt-0.5 block text-[10px] text-mut">{timeAgo(s.last_activity_at)}</span>
                </span>
              </button>
            ))
          )}
        </div>

        <div className={cn('mt-auto border-t border-line/70 p-3', sidebarCollapsed && 'lg:px-2')}>
          {!sidebarCollapsed && (
            <button onClick={newChat} className={cn('mb-2 flex h-9 w-full items-center justify-center gap-2 rounded-lg border border-dashed border-line text-xs font-medium text-sec transition hover:border-brand/40 hover:bg-brand/5 hover:text-ink', sidebarCollapsed ? 'hidden' : 'hidden lg:flex')}>
              <SquarePen className="h-3.5 w-3.5" /> New analysis
            </button>
          )}
          <button
            onClick={() => setSettingsOpen(true)}
            title="Settings"
            className={cn('flex h-9 w-full items-center gap-2.5 rounded-lg px-2.5 text-xs text-sec transition hover:bg-elevated hover:text-ink', sidebarCollapsed && 'lg:justify-center lg:px-0')}
          >
            <Settings className="h-4 w-4 shrink-0" />
            <span className={cn(sidebarCollapsed ? 'hidden' : 'hidden lg:block')}>Settings</span>
          </button>
          <button
            onClick={() => setSettingsOpen(true)}
            title="Workspace profile"
            className={cn('mt-1 flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left transition hover:bg-elevated', sidebarCollapsed && 'lg:justify-center lg:px-0')}
          >
            <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-gradient-to-br from-[#3b2c62] to-[#241c39] text-[11px] font-semibold text-[#cdbdff] ring-1 ring-brand/25">
              <UserRound className="h-4 w-4" />
            </span>
            <span className={cn('min-w-0 flex-1', sidebarCollapsed ? 'hidden' : 'hidden lg:block')}>
              <span className="block truncate text-[11.5px] font-medium text-ink">Research workspace</span>
              <span className="block truncate text-[10px] text-mut">Local · private by design</span>
            </span>
          </button>
        </div>
      </aside>

      {/* Main column */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Mobile top bar */}
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-line bg-[#0B0A12]/90 px-4 backdrop-blur md:hidden">
          <div className="flex items-center gap-2.5">
            <div className="grid h-8 w-8 place-items-center rounded-lg bg-gradient-to-br from-[#b49cff] via-brand to-[#5b3bc4]">
              <Sparkles className="h-4 w-4 text-white" />
            </div>
            <div>
              <div className="text-[10px] font-semibold uppercase tracking-[0.16em] text-mut">AURELIA</div>
              <div className="text-[13px] font-semibold leading-tight text-ink">{meta.title}</div>
            </div>
          </div>
          <div className="flex items-center gap-1.5">
            <span className={cn('h-2 w-2 rounded-full', online ? 'bg-ok' : 'bg-bad')} title={online ? 'Local model online' : 'Backend unreachable'} />
            <button onClick={() => setNotificationsOpen(true)} className="grid h-9 w-9 place-items-center rounded-lg text-sec transition hover:bg-elevated hover:text-ink" aria-label="Notifications">
              <Bell className="h-[18px] w-[18px]" />
            </button>
            <button onClick={() => setSettingsOpen(true)} className="grid h-9 w-9 place-items-center rounded-lg text-sec transition hover:bg-elevated hover:text-ink" aria-label="Settings">
              <Settings className="h-[18px] w-[18px]" />
            </button>
          </div>
        </header>

        {/* Desktop header */}
        <header className="sticky top-0 z-20 hidden h-[68px] shrink-0 items-center justify-between gap-4 border-b border-line/70 bg-[#0B0A12]/80 px-6 backdrop-blur-xl md:flex lg:px-8">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-[10px] font-medium uppercase tracking-[0.14em] text-mut">
              <span>Workspace</span>
              <span className="text-mut/50">/</span>
              <span className="text-sec">{meta.title}</span>
            </div>
            <h1 className="mt-0.5 truncate text-[19px] font-semibold tracking-[-0.02em] text-ink">{meta.title}</h1>
          </div>
          <div className="flex items-center gap-2">
            <span className="hidden items-center gap-1.5 rounded-full border border-line bg-surface/70 px-2.5 py-1 text-[11px] text-sec xl:inline-flex">
              <LockKeyhole className="h-3 w-3 text-ok" /> No external LLM API
            </span>
            <span
              className={cn(
                'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium',
                online ? 'border-ok/25 bg-ok/[0.07] text-ok' : 'border-bad/25 bg-bad/[0.07] text-bad',
              )}
              title={online ? `${status?.model.algorithm} · ${status?.model.name}` : 'Cannot reach backend'}
            >
              <span className={cn('h-1.5 w-1.5 rounded-full', online ? 'bg-ok' : 'bg-bad', !statusQuery.isLoading && online && 'animate-soft-pulse')} />
              {statusQuery.isLoading ? 'Checking…' : online ? 'Local model online' : 'Backend offline'}
            </span>
            <button onClick={() => setNotificationsOpen(true)} className="relative grid h-9 w-9 place-items-center rounded-lg text-sec transition hover:bg-elevated hover:text-ink" aria-label="Notifications" title="Notifications">
              <Bell className="h-[17px] w-[17px]" />
              <span className="absolute right-2 top-2 h-1.5 w-1.5 rounded-full bg-brand ring-2 ring-[#0B0A12]" />
            </button>
            <button onClick={() => setSettingsOpen(true)} className="grid h-9 w-9 place-items-center rounded-lg text-sec transition hover:bg-elevated hover:text-ink" aria-label="Settings" title="Settings">
              <Settings className="h-[17px] w-[17px]" />
            </button>
          </div>
        </header>

        <main className="min-w-0 flex-1 px-4 pb-28 pt-5 sm:px-6 md:pb-10 md:pt-6 lg:px-8">
          <div className="mx-auto w-full max-w-[1480px]">
            <div className="mb-5 hidden md:block">
              <p className="text-[13px] text-sec">{meta.subtitle}</p>
            </div>
            <Outlet />
          </div>
        </main>
      </div>

      {/* Mobile bottom navigation */}
      <nav className="fixed inset-x-0 bottom-0 z-40 grid grid-cols-5 border-t border-line bg-sidebar/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-xl md:hidden" aria-label="Mobile navigation">
        {NAV.map((item) => {
          const Icon = item.icon
          const active = activeTab === item.tab
          return (
            <NavLink key={item.tab} to={item.to} className={cn('relative flex flex-col items-center justify-center gap-1 py-2.5 text-[10px] font-medium transition-colors', active ? 'text-[#c9b7ff]' : 'text-mut')}>
              {active && <span className="absolute top-0 h-[2px] w-8 rounded-full bg-brand" />}
              <Icon className="h-[19px] w-[19px]" strokeWidth={active ? 2.2 : 1.8} />
              {item.label}
            </NavLink>
          )
        })}
      </nav>

      <SettingsModal open={settingsOpen} onOpenChange={setSettingsOpen} status={status} onReset={() => { resetWorkspace(); setNotificationsOpen(false) }} />
      <NotificationsModal open={notificationsOpen} onOpenChange={setNotificationsOpen} online={online} sandboxMode={status?.sandbox.mode} modelName={status?.model.name} />
      <Toaster />
    </div>
  )
}

function SettingsModal({ open, onOpenChange, status, onReset }: { open: boolean; onOpenChange: (v: boolean) => void; status: any; onReset: () => void }) {
  const resetWorkspace = useAppStore((s) => s.resetWorkspace)
  const collapsed = useAppStore((s) => s.sidebarCollapsed)
  const setSidebarCollapsed = useAppStore((s) => s.setSidebarCollapsed)
  const toggleSidebar = () => setSidebarCollapsed(!collapsed)
  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      title="Workspace settings"
      description="Everything runs locally on this machine. Review the model, execution and privacy posture."
      size="lg"
      footer={<Button variant="secondary" onClick={() => onOpenChange(false)}>Close</Button>}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <section className="rounded-xl border border-line bg-surface p-4">
          <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-ink"><Cpu className="h-4 w-4 text-brand" /> Local language model</div>
          <KeyValue label="Provider"><Badge tone="brand" dot>{status?.model?.provider ?? 'Local'}</Badge></KeyValue>
          <KeyValue label="Model">{status?.model?.name ?? 'aurelia-intent-logreg'}</KeyValue>
          <KeyValue label="Algorithm">{status?.model?.algorithm ?? 'TF-IDF + logistic regression'}</KeyValue>
          <KeyValue label="Training examples">{status?.model?.training_examples ?? '—'}</KeyValue>
          <KeyValue label="Training accuracy">{status?.model?.training_accuracy != null ? `${(status.model.training_accuracy * 100).toFixed(1)}%` : '—'}</KeyValue>
          <KeyValue label="External API calls"><Badge tone="ok">Never</Badge></KeyValue>
        </section>
        <section className="rounded-xl border border-line bg-surface p-4">
          <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-ink"><ShieldCheck className="h-4 w-4 text-ok" /> Verification & execution</div>
          <KeyValue label="Trust policy">{status?.trust_policy_version ?? '—'}</KeyValue>
          <KeyValue label="Sandbox mode">{status?.sandbox?.mode ?? '—'}</KeyValue>
          <KeyValue label="Containerized">{status?.sandbox?.containerized ? 'Yes (Docker)' : 'No — isolated subprocess'}</KeyValue>
          <KeyValue label="Timeout">{status?.sandbox?.timeout_seconds ?? '—'} s</KeyValue>
          <KeyValue label="Memory limit">{status?.sandbox?.memory_limit_mb ?? '—'} MB</KeyValue>
          <KeyValue label="Network in worker">{status?.sandbox?.network_disabled_in_worker ? 'Blocked' : 'Unknown'}</KeyValue>
          <p className="mt-2 rounded-lg border border-warn/20 bg-warn/[0.06] px-2.5 py-2 text-[11px] leading-relaxed text-warn/90">
            Calculations run in a hardened subprocess with restricted sockets and resource limits. This is not a Docker container.
          </p>
        </section>
        <section className="rounded-xl border border-line bg-surface p-4">
          <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-ink"><HardDrive className="h-4 w-4 text-info" /> Data & storage</div>
          <KeyValue label="Datasets">{status?.counts?.datasets ?? '—'}</KeyValue>
          <KeyValue label="Analyses">{status?.counts?.analyses ?? '—'}</KeyValue>
          <KeyValue label="Max upload size">{status?.limits?.max_upload_mb ?? 25} MB</KeyValue>
          <KeyValue label="Database">{status?.database?.engine ?? 'SQLite'} (local)</KeyValue>
          <KeyValue label="Dataset versions">Immutable; originals are preserved</KeyValue>
        </section>
        <section className="rounded-xl border border-line bg-surface p-4">
          <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-ink"><Settings className="h-4 w-4 text-sec" /> Interface</div>
          <div className="flex items-center justify-between gap-3 py-2">
            <div>
              <div className="text-xs font-medium text-ink">Collapse sidebar</div>
              <div className="text-[11px] text-mut">Show navigation as icons only on desktop.</div>
            </div>
            <button
              role="switch"
              aria-checked={collapsed}
              onClick={toggleSidebar}
              className={cn('relative h-5 w-9 shrink-0 rounded-full transition-colors', collapsed ? 'bg-brand' : 'bg-line')}
              aria-label="Toggle collapsed sidebar"
            >
              <span className={cn('absolute top-0.5 h-4 w-4 rounded-full bg-white transition-all', collapsed ? 'left-[18px]' : 'left-0.5')} />
            </button>
          </div>
          <div className="mt-2 flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" onClick={() => { resetWorkspace(); onOpenChange(false) }}>Reset workspace selections</Button>
            <Button variant="ghost" size="sm" onClick={toggleSidebar}>Toggle sidebar</Button>
          </div>
          <p className="mt-2 text-[11px] leading-relaxed text-mut">Selections are kept in this browser only. Reset clears the active dataset, chat and evidence panel.</p>
        </section>
      </div>
    </Modal>
  )
}

function NotificationsModal({ open, onOpenChange, online, sandboxMode, modelName }: { open: boolean; onOpenChange: (v: boolean) => void; online: boolean; sandboxMode?: string; modelName?: string }) {
  const items = [
    { icon: online ? CheckCircle2 : XCircle, tone: online ? 'text-ok' : 'text-bad', title: online ? 'Backend is online' : 'Backend is unreachable', body: online ? `Local model “${modelName ?? 'aurelia-intent-logreg'}” is loaded and ready.` : 'Start the FastAPI server to plan and execute analyses.' },
    { icon: LockKeyhole, tone: 'text-info', title: 'No external LLM APIs', body: 'Intent classification, planning and explanations all run on the local model. Your questions never leave this machine.' },
    { icon: Activity, tone: 'text-brand', title: `Sandbox: ${sandboxMode ?? 'subprocess'}`, body: 'Analytics workers run in an isolated Python process with blocked sockets. Not a Docker container.' },
    { icon: Radio, tone: 'text-warn', title: 'Traffic data is synthetic', body: 'The eight sensors and 14 days of 15-minute observations are simulated sample data, not live road measurements.' },
  ]
  return (
    <Modal open={open} onOpenChange={onOpenChange} title="Notifications" description="Workspace notices generated from the live system status." size="sm" footer={<Button variant="secondary" onClick={() => onOpenChange(false)}>Close</Button>}>
      <div className="space-y-2.5">
        {items.map((item, i) => {
          const Icon = item.icon
          return (
            <div key={i} className="flex gap-3 rounded-xl border border-line bg-surface p-3">
              <Icon className={cn('mt-0.5 h-4 w-4 shrink-0', item.tone)} />
              <div>
                <div className="text-xs font-semibold text-ink">{item.title}</div>
                <div className="mt-1 text-[11.5px] leading-relaxed text-sec">{item.body}</div>
              </div>
            </div>
          )
        })}
      </div>
    </Modal>
  )
}

function Toaster() {
  const { toasts, dismiss } = useToastStore()
  const icons = {
    success: <CheckCircle2 className="h-4 w-4 text-ok" />,
    error: <XCircle className="h-4 w-4 text-bad" />,
    info: <Info className="h-4 w-4 text-info" />,
    warning: <AlertTriangle className="h-4 w-4 text-warn" />,
  }
  const borders = {
    success: 'border-ok/25',
    error: 'border-bad/30',
    info: 'border-info/25',
    warning: 'border-warn/30',
  }
  return (
    <div className="pointer-events-none fixed right-3 top-3 z-[80] flex w-[calc(100vw-1.5rem)] max-w-sm flex-col gap-2 sm:right-5 sm:top-5" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className={cn('animate-fade-up pointer-events-auto flex items-start gap-2.5 rounded-xl border bg-[#1d1a29]/95 p-3.5 shadow-[0_20px_50px_-12px_rgba(0,0,0,0.8)] backdrop-blur', borders[t.kind])} role="alert">
          <span className="mt-0.5 shrink-0">{icons[t.kind]}</span>
          <div className="min-w-0 flex-1">
            <div className="text-xs font-semibold text-ink">{t.title}</div>
            {t.message && <div className="mt-0.5 break-words text-[11.5px] leading-relaxed text-sec">{t.message}</div>}
          </div>
          <button onClick={() => dismiss(t.id)} className="shrink-0 rounded p-0.5 text-mut transition hover:text-ink" aria-label="Dismiss notification">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ))}
    </div>
  )
}
