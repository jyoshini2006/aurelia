import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle, ArrowDown, ArrowRight, ArrowUp, ArrowUpDown, BarChart3, Check, CheckCircle2, ChevronLeft, ChevronRight, Columns3,
  Database, FileSpreadsheet, FileUp, History, Info, Layers, Search, ShieldCheck, Sparkles, Table2, Trash2, UploadCloud, Wand2, X,
} from 'lucide-react'
import { flexRender, getCoreRowModel, useReactTable, type ColumnDef, type SortingState } from '@tanstack/react-table'
import { api, getErrorMessage } from '../lib/api'
import { cn, formatBytes, formatDateTime, formatNumber, formatPct, humanize, timeAgo } from '../lib/format'
import type { ColumnProfile, Dataset, DatasetProfile, QualityIssue } from '../lib/types'
import { useAppStore, toast } from '../state/store'
import ChartViewer from '../components/ChartViewer'
import { Badge, Button, Card, CardHeader, Drawer, EmptyState, ErrorBlock, LoadingBlock, Modal, ProgressBar, ScoreRing, Segmented, Skeleton, Tip } from '../components/ui'

type DataTab = 'overview' | 'columns' | 'quality' | 'versions'

const SEVERITY_TONE: Record<string, 'bad' | 'warn' | 'info'> = { high: 'bad', medium: 'warn', low: 'info' }
const SEMANTIC_TONE: Record<string, string> = {
  numeric: 'bg-info/10 text-info border-info/25',
  categorical: 'bg-brand/10 text-[#c7b3ff] border-brand/25',
  text: 'bg-brand/10 text-[#c7b3ff] border-brand/25',
  boolean: 'bg-ok/10 text-ok border-ok/25',
  datetime: 'bg-warn/10 text-warn border-warn/25',
  identifier: 'bg-elevated text-sec border-line',
  empty: 'bg-elevated text-mut border-line',
}

export default function DataPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { activeDatasetId, setActiveDatasetId } = useAppStore()
  const [tab, setTab] = useState<DataTab>('overview')
  const [sampleOpen, setSampleOpen] = useState(false)
  const [uploadOpen, setUploadOpen] = useState(false)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [qualityOpen, setQualityOpen] = useState(false)
  const [cleanOpen, setCleanOpen] = useState(false)
  const [selectedColumn, setSelectedColumn] = useState<string | null>(null)

  const datasetsQuery = useQuery({ queryKey: ['datasets', 'all'], queryFn: () => api.listDatasets(1, 100) })
  const datasets = datasetsQuery.data?.items ?? []
  const dataset = datasets.find((d) => d.dataset_id === activeDatasetId) ?? null

  const profileQuery = useQuery({
    queryKey: ['dataset', activeDatasetId, 'profile'],
    queryFn: () => api.profile(activeDatasetId!),
    enabled: !!activeDatasetId,
  })
  const profile = profileQuery.data ?? null

  const versionsQuery = useQuery({
    queryKey: ['dataset', activeDatasetId, 'versions'],
    queryFn: () => api.versions(activeDatasetId!),
    enabled: !!activeDatasetId && tab === 'versions',
  })

  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [sorting, setSorting] = useState<SortingState>([])

  useEffect(() => {
    const t = window.setTimeout(() => { setSearch(searchInput.trim()); setPage(1) }, 350)
    return () => window.clearTimeout(t)
  }, [searchInput])

  useEffect(() => { setPage(1); setSorting([]); setSearchInput(''); setSearch(''); setSelectedColumn(null); setTab('overview') }, [activeDatasetId])

  const previewQuery = useQuery({
    queryKey: ['dataset', activeDatasetId, 'preview', page, pageSize, search, sorting],
    queryFn: () => api.preview(activeDatasetId!, {
      page, page_size: pageSize, search: search || undefined,
      sort_by: sorting[0]?.id ?? undefined, order: sorting[0] ? (sorting[0].desc ? 'desc' : 'asc') : undefined,
    }),
    enabled: !!activeDatasetId,
    placeholderData: keepPreviousData,
  })

  useEffect(() => {
    if (!profile) return
    if (selectedColumn && profile.column_profiles.some((c) => c.name === selectedColumn)) return
    const preferred = profile.column_profiles.find((c) => c.semantic_type === 'numeric') ?? profile.column_profiles[0]
    setSelectedColumn(preferred?.name ?? null)
  }, [profile, selectedColumn])

  const refreshDataset = useCallback(() => {
    queryClient.invalidateQueries({ queryKey: ['datasets'] })
    queryClient.invalidateQueries({ queryKey: ['dataset', activeDatasetId] })
  }, [queryClient, activeDatasetId])

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteDataset(id),
    onSuccess: () => {
      toast.success('Dataset deleted', 'The dataset and its immutable versions were removed.')
      setDeleteOpen(false)
      if (activeDatasetId) setActiveDatasetId(null)
      queryClient.invalidateQueries({ queryKey: ['datasets'] })
      queryClient.removeQueries({ queryKey: ['dataset', activeDatasetId] })
    },
    onError: (err) => toast.error('Could not delete dataset', getErrorMessage(err)),
  })

  if (datasetsQuery.isLoading) return <DataSkeleton />
  if (datasetsQuery.isError) return <ErrorBlock title="Datasets are unavailable" message={getErrorMessage(datasetsQuery.error)} onRetry={() => datasetsQuery.refetch()} />

  if (!dataset) {
    return (
      <>
        <EmptyState
          icon={<Database className="h-5 w-5" />}
          title="Start with a dataset"
          message="Load a synthetic sample dataset or upload a CSV/Excel file. AURELIA profiles it automatically, scores its quality and preserves the original version."
          action={
            <div className="flex flex-wrap justify-center gap-2">
              <Button onClick={() => setSampleOpen(true)}><Sparkles className="h-4 w-4" /> Load a sample dataset</Button>
              <Button variant="secondary" onClick={() => setUploadOpen(true)}><UploadCloud className="h-4 w-4" /> Upload data</Button>
            </div>
          }
          className="min-h-[420px]"
        />
        <SampleModal open={sampleOpen} onOpenChange={setSampleOpen} onLoaded={(d) => { setActiveDatasetId(d.dataset_id); queryClient.invalidateQueries({ queryKey: ['datasets'] }); setSampleOpen(false) }} />
        <UploadModal open={uploadOpen} onOpenChange={setUploadOpen} onUploaded={(d) => { setActiveDatasetId(d.dataset_id); queryClient.invalidateQueries({ queryKey: ['datasets'] }); setUploadOpen(false) }} />
      </>
    )
  }

  return (
    <div className="space-y-5">
      {/* Dataset toolbar */}
      <div className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
        <div className="flex min-w-0 flex-wrap items-center gap-2.5">
          <div className="relative">
            <select
              value={dataset.dataset_id}
              onChange={(e) => setActiveDatasetId(e.target.value)}
              className="h-10 max-w-[280px] cursor-pointer appearance-none truncate rounded-[10px] border border-line bg-surface pl-3 pr-9 text-sm font-semibold text-ink transition hover:border-brand/40"
              aria-label="Active dataset"
            >
              {datasets.map((d) => <option key={d.dataset_id} value={d.dataset_id} className="bg-elevated">{d.name}</option>)}
            </select>
            <ChevronDownIcon className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mut" />
          </div>
          {dataset.is_sample && <Badge tone="brand" dot>Synthetic sample</Badge>}
          <Badge tone="neutral">v{dataset.current_version}</Badge>
          {profile && <QualityBadge score={profile.quality.overall} band={profile.quality.band} />}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" size="sm" onClick={() => setSampleOpen(true)}><Sparkles className="h-3.5 w-3.5" /> Samples</Button>
          <Button variant="secondary" size="sm" onClick={() => setUploadOpen(true)}><UploadCloud className="h-3.5 w-3.5" /> Upload</Button>
          <Button variant="ghost" size="icon" className="text-mut hover:text-bad" onClick={() => setDeleteOpen(true)} title="Delete dataset" aria-label="Delete dataset"><Trash2 className="h-4 w-4" /></Button>
        </div>
      </div>

      {dataset.is_sample && (
        <div className="flex items-start gap-2.5 rounded-xl border border-brand/20 bg-brand/[0.055] px-3.5 py-2.5 text-xs leading-relaxed text-sec">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand" />
          <span><span className="font-medium text-ink">{dataset.name}</span> is synthetic sample data generated for demonstration. {dataset.description}</span>
        </div>
      )}

      {/* Stat cards */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
        <StatCard label="Rows" value={formatNumber(profile?.rows ?? dataset.rows, 0)} caption={`${dataset.rows.toLocaleString()} records`} icon={<Table2 className="h-4 w-4" />} loading={profileQuery.isLoading} />
        <StatCard label="Columns" value={formatNumber(profile?.columns ?? dataset.columns, 0)} caption={`${profile?.numeric_columns.length ?? 0} numeric · ${profile?.categorical_columns.length ?? 0} categorical`} icon={<Columns3 className="h-4 w-4" />} loading={profileQuery.isLoading} />
        <div className="rounded-xl border border-line bg-surface px-4 py-3.5">
          <div className="text-[10.5px] font-semibold uppercase tracking-[0.1em] text-mut">Quality score</div>
          {profile ? (
            <div className="mt-1.5 flex items-center gap-3">
              <ScoreRing value={profile.quality.overall} tone={profile.quality.overall >= 90 ? 'ok' : profile.quality.overall >= 70 ? 'warn' : 'bad'} size={42} />
              <div>
                <div className="text-sm font-semibold text-ink">{profile.quality.band}</div>
                <div className="text-[11px] text-mut">{profile.issues.length} finding{profile.issues.length === 1 ? '' : 's'} · {profile.quality.issue_counts.high} high</div>
              </div>
            </div>
          ) : <Skeleton className="mt-2 h-10 w-28" />}
        </div>
        <StatCard label="Missing cells" value={profile ? formatNumber(profile.missing_cells, 0) : '—'} caption={profile ? `${formatPct(profile.quality.missing_pct)} of all cells` : ''} tone={profile && profile.quality.missing_pct > 5 ? 'warn' : undefined} icon={<AlertTriangle className="h-4 w-4" />} loading={profileQuery.isLoading} />
        <StatCard label="Duplicate rows" value={profile ? formatNumber(profile.duplicate_rows, 0) : '—'} caption={profile ? `${formatPct(profile.quality.duplicate_pct)} of rows` : ''} icon={<Layers className="h-4 w-4" />} loading={profileQuery.isLoading} />
      </div>

      {/* Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-0">
        <Segmented
          value={tab}
          onChange={setTab}
          className="border-0 bg-transparent p-0"
          options={[
            { value: 'overview', label: 'Overview' },
            { value: 'columns', label: 'Columns', count: profile?.column_profiles.length },
            { value: 'quality', label: 'Quality', count: profile?.issues.length },
            { value: 'versions', label: 'Versions', count: dataset.current_version },
          ]}
        />
        <div className="hidden pb-1 text-[11px] text-mut sm:block">Updated {timeAgo(dataset.updated_at)}</div>
      </div>

      {profileQuery.isLoading && <LoadingBlock label="Profiling dataset…" />}
      {profileQuery.isError && <ErrorBlock title="Could not load the profile" message={getErrorMessage(profileQuery.error)} onRetry={() => profileQuery.refetch()} />}

      {profile && tab === 'overview' && (
        <OverviewTab
          dataset={dataset} profile={profile} previewQuery={previewQuery}
          page={page} setPage={setPage} pageSize={pageSize} setPageSize={setPageSize}
          searchInput={searchInput} setSearchInput={setSearchInput} sorting={sorting} setSorting={setSorting}
          onOpenQuality={() => setQualityOpen(true)} onOpenClean={() => setCleanOpen(true)}
          onAsk={(q) => navigate('/ask', { state: { question: q } })} onSeeColumns={() => setTab('columns')}
        />
      )}
      {profile && tab === 'columns' && <ColumnsTab profile={profile} selected={selectedColumn} onSelect={setSelectedColumn} />}
      {profile && tab === 'quality' && (
        <QualityTab profile={profile} onOpenQuality={() => setQualityOpen(true)} onOpenClean={() => setCleanOpen(true)} onOpenColumns={() => setTab('columns')} />
      )}
      {tab === 'versions' && <VersionsTab query={versionsQuery} dataset={dataset} />}

      <SampleModal open={sampleOpen} onOpenChange={setSampleOpen} onLoaded={(d) => { setActiveDatasetId(d.dataset_id); queryClient.invalidateQueries({ queryKey: ['datasets'] }); setSampleOpen(false) }} />
      <UploadModal open={uploadOpen} onOpenChange={setUploadOpen} onUploaded={(d) => { setActiveDatasetId(d.dataset_id); queryClient.invalidateQueries({ queryKey: ['datasets'] }); setUploadOpen(false) }} />
      <QualityDrawer open={qualityOpen} onOpenChange={setQualityOpen} profile={profile} datasetName={dataset.name} onClean={() => { setQualityOpen(false); setCleanOpen(true) }} />
      <CleaningModal
        open={cleanOpen} onOpenChange={setCleanOpen} dataset={dataset} profile={profile}
        onApplied={(result) => {
          setCleanOpen(false)
          refreshDataset()
          toast.success(`Cleaning applied as v${result.new_version.version_number}`, `${result.new_version.rows.toLocaleString()} rows now in the active version. Original version v1 is preserved.`)
          setTab('versions')
        }}
      />
      <Modal
        open={deleteOpen} onOpenChange={setDeleteOpen} title="Delete this dataset?" size="sm"
        description="This removes the dataset, its versions and its profiles. Analyses that used it will no longer be reproducible."
        footer={<><Button variant="ghost" onClick={() => setDeleteOpen(false)}>Cancel</Button><Button variant="danger" loading={deleteMutation.isPending} onClick={() => deleteMutation.mutate(dataset.dataset_id)}><Trash2 className="h-4 w-4" /> Delete dataset</Button></>}
      >
        <p className="text-sm text-sec">You are about to delete <span className="font-semibold text-ink">{dataset.name}</span>. This cannot be undone.</p>
      </Modal>
    </div>
  )
}

/* --------------------------------- Sub-components --------------------------------- */

function ChevronDownIcon({ className }: { className?: string }) {
  return <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" className={className} aria-hidden><path d="M5 7.5l5 5 5-5" strokeLinecap="round" strokeLinejoin="round" /></svg>
}

function QualityBadge({ score, band }: { score: number; band: string }) {
  const tone = score >= 90 ? 'ok' : score >= 70 ? 'warn' : 'bad'
  return <Badge tone={tone} dot>{band} · {Math.round(score)}/100</Badge>
}

function StatCard({ label, value, caption, icon, tone, loading }: { label: string; value: string; caption?: string; icon?: React.ReactNode; tone?: 'warn' | 'bad'; loading?: boolean }) {
  return (
    <div className="rounded-xl border border-line bg-surface px-4 py-3.5 transition-colors hover:border-[#3d3650]">
      <div className="flex items-center justify-between">
        <span className="text-[10.5px] font-semibold uppercase tracking-[0.1em] text-mut">{label}</span>
        <span className={cn('text-mut', tone === 'warn' && 'text-warn', tone === 'bad' && 'text-bad')}>{icon}</span>
      </div>
      {loading ? <Skeleton className="mt-2 h-7 w-20" /> : <div className={cn('mt-1 text-[22px] font-semibold leading-tight tracking-[-0.02em] tabular-nums text-ink', tone === 'warn' && 'text-warn', tone === 'bad' && 'text-bad')}>{value}</div>}
      {caption && <div className="mt-0.5 truncate text-[11px] text-mut">{caption}</div>}
    </div>
  )
}

function DataSkeleton() {
  return (
    <div className="space-y-5">
      <Skeleton className="h-10 w-64" />
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">{[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-[92px]" />)}</div>
      <Skeleton className="h-[420px] w-full" />
    </div>
  )
}

/* --------------------------------- Overview --------------------------------- */

function OverviewTab({
  dataset, profile, previewQuery, page, setPage, pageSize, setPageSize, searchInput, setSearchInput, sorting, setSorting, onOpenQuality, onOpenClean, onAsk, onSeeColumns,
}: {
  dataset: Dataset
  profile: DatasetProfile
  previewQuery: any
  page: number
  setPage: (n: number) => void
  pageSize: number
  setPageSize: (n: number) => void
  searchInput: string
  setSearchInput: (v: string) => void
  sorting: SortingState
  setSorting: (s: SortingState) => void
  onOpenQuality: () => void
  onOpenClean: () => void
  onAsk: (q: string) => void
  onSeeColumns: () => void
}) {
  const preview = previewQuery.data
  const columns = useMemo<ColumnDef<Record<string, any>>[]>(() => {
    if (!preview) return []
    return preview.columns.map((col: any) => ({
      id: col.name,
      accessorFn: (row: Record<string, any>) => row[col.name],
      header: col.name,
      enableSorting: true,
      cell: (info: any) => {
        const v = info.getValue() as any
        if (v === null || v === undefined || v === '') return <span className="text-mut/60">—</span>
        if (typeof v === 'number') return <span className="tabular">{formatNumber(v, 4)}</span>
        if (typeof v === 'object') return <span className="text-[11px] text-mut">{JSON.stringify(v)}</span>
        const s = String(v)
        return <span title={s.length > 30 ? s : undefined}>{s.length > 34 ? `${s.slice(0, 33)}…` : s}</span>
      },
    }))
  }, [preview])
  const table = useReactTable({
    data: preview?.rows ?? [],
    columns,
    state: { sorting },
    onSortingChange: (updater) => {
      const next = typeof updater === 'function' ? updater(sorting) : updater
      setSorting(next.slice(-1))
      setPage(1)
    },
    manualSorting: true,
    manualPagination: true,
    pageCount: preview?.pages ?? 1,
    getCoreRowModel: getCoreRowModel(),
  })

  const heatmapChart = useMemo(() => {
    if (!profile.correlations || profile.correlations.columns.length < 2) return null
    return {
      id: 'corr', type: 'heatmap', title: 'Correlation matrix', x_label: '', y_label: '',
      data: { z: profile.correlations.values, x: profile.correlations.columns, y: profile.correlations.columns },
      description: 'Pearson correlation coefficients between numeric columns. Positive values are warm; negative values are cool.',
    }
  }, [profile.correlations])

  const q = profile.quality
  return (
    <div className="grid gap-5 xl:grid-cols-[minmax(0,1.65fr)_minmax(300px,1fr)]">
      <div className="min-w-0 space-y-5">
        {/* Preview */}
        <Card className="overflow-hidden">
          <CardHeader
            title="Data preview" subtitle={`Browse the active version (v${dataset.current_version}) · ${profile.rows.toLocaleString()} rows`}
            icon={<Table2 className="h-4 w-4" />}
            action={
              <div className="relative hidden sm:block">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-mut" />
                <input value={searchInput} onChange={(e) => setSearchInput(e.target.value)} placeholder="Search rows…" className="h-8 w-48 rounded-lg border border-line bg-bg/60 pl-8 pr-7 text-xs text-ink transition focus:border-brand/50" aria-label="Search dataset rows" />
                {searchInput && <button onClick={() => setSearchInput('')} className="absolute right-2 top-1/2 -translate-y-1/2 text-mut hover:text-ink" aria-label="Clear search"><X className="h-3 w-3" /></button>}
              </div>
            }
          />
          <div className="px-5 pb-2 sm:hidden">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-mut" />
              <input value={searchInput} onChange={(e) => setSearchInput(e.target.value)} placeholder="Search rows…" className="h-9 w-full rounded-lg border border-line bg-bg/60 pl-8 pr-3 text-xs text-ink" aria-label="Search dataset rows" />
            </div>
          </div>
          {previewQuery.isError ? (
            <div className="p-5"><ErrorBlock title="Preview failed" message={getErrorMessage(previewQuery.error)} onRetry={() => previewQuery.refetch()} /></div>
          ) : (
            <>
              <div className="scrollbar-thin overflow-x-auto">
                <table className="w-full min-w-max border-collapse text-left text-xs">
                  <thead>
                    {table.getHeaderGroups().map((hg) => (
                      <tr key={hg.id}>
                        <th className="w-10 border-y border-line bg-bg/40 px-3 py-2 text-[10px] font-semibold text-mut">#</th>
                        {hg.headers.map((header) => {
                          const sorted = header.column.getIsSorted()
                          return (
                            <th key={header.id} className="border-y border-line bg-bg/40 px-3 py-2">
                              <button onClick={header.column.getToggleSortingHandler()} className="group inline-flex items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-[0.05em] text-sec transition hover:text-ink">
                                {flexRender(header.column.columnDef.header, header.getContext())}
                                {sorted === 'asc' ? <ArrowUp className="h-3 w-3 text-brand" /> : sorted === 'desc' ? <ArrowDown className="h-3 w-3 text-brand" /> : <ArrowUpDown className="h-3 w-3 text-mut/50 group-hover:text-sec" />}
                              </button>
                            </th>
                          )
                        })}
                      </tr>
                    ))}
                  </thead>
                  <tbody className={cn(previewQuery.isFetching && 'opacity-55 transition-opacity')}>
                    {table.getRowModel().rows.length === 0 ? (
                      <tr><td colSpan={(preview?.columns.length ?? 0) + 1} className="px-4 py-10 text-center text-xs text-mut">{previewQuery.isLoading ? 'Loading rows…' : 'No rows match this search.'}</td></tr>
                    ) : (
                      table.getRowModel().rows.map((row, idx) => (
                        <tr key={row.id} className={cn('border-b border-line/45 transition-colors hover:bg-elevated/45', idx % 2 === 1 && 'bg-[#13111d]/35')}>
                          <td className="px-3 py-2 text-[10px] text-mut tabular">{(page - 1) * pageSize + idx + 1}</td>
                          {row.getVisibleCells().map((cell) => (
                            <td key={cell.id} className="max-w-[240px] truncate whitespace-nowrap px-3 py-2 text-sec">{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>
                          ))}
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-2.5">
                <div className="text-[11px] text-mut">
                  {preview ? <>Showing <span className="text-sec">{Math.min((page - 1) * pageSize + 1, preview.total_rows_unfiltered)}–{Math.min(page * pageSize, preview.total_rows_unfiltered)}</span> of {preview.total_rows_unfiltered.toLocaleString()}{preview.search ? ` · ${preview.total_rows} matching` : ''}</> : 'Loading…'}
                </div>
                <div className="flex items-center gap-2">
                  <select value={pageSize} onChange={(e) => { setPageSize(Number(e.target.value)); setPage(1) }} className="h-7 rounded-md border border-line bg-surface px-1.5 text-[11px] text-sec" aria-label="Rows per page">
                    {[10, 25, 50].map((n) => <option key={n} value={n}>{n} / page</option>)}
                  </select>
                  <Button variant="secondary" size="icon" className="h-7 w-7" disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="Previous page"><ChevronLeft className="h-3.5 w-3.5" /></Button>
                  <span className="min-w-[54px] text-center text-[11px] text-sec tabular">{page} / {preview?.pages ?? 1}</span>
                  <Button variant="secondary" size="icon" className="h-7 w-7" disabled={!preview || page >= preview.pages} onClick={() => setPage(page + 1)} aria-label="Next page"><ChevronRight className="h-3.5 w-3.5" /></Button>
                </div>
              </div>
            </>
          )}
        </Card>

        {/* Correlation heatmap */}
        {heatmapChart && (
          <Card>
            <CardHeader title="Correlation map" subtitle="Pearson relationships across numeric columns" icon={<BarChart3 className="h-4 w-4" />} action={<Badge tone="neutral">{profile.correlations?.columns.length} numeric columns</Badge>} />
            <div className="px-3 pb-4">
              <ChartViewer chart={heatmapChart} height={Math.max(260, 64 + profile.correlations!.columns.length * 34)} />
            </div>
          </Card>
        )}
      </div>

      <div className="min-w-0 space-y-5">
        {/* Quality summary */}
        <Card>
          <CardHeader title="Data quality" subtitle="Deterministic checks on the active version" icon={<ShieldCheck className="h-4 w-4" />} action={<Button variant="ghost" size="sm" onClick={onOpenQuality} className="-mr-2 text-brand">Report <ArrowRight className="h-3.5 w-3.5" /></Button>} />
          <div className="px-5 pb-4">
            <div className="flex items-center gap-4 rounded-xl border border-line bg-bg/40 p-3.5">
              <ScoreRing value={q.overall} size={64} stroke={5} tone={q.overall >= 90 ? 'ok' : q.overall >= 70 ? 'warn' : 'bad'} />
              <div className="min-w-0">
                <div className="text-sm font-semibold text-ink">{q.band} quality</div>
                <div className="mt-1 text-[11.5px] leading-relaxed text-sec">Scored {q.overall.toFixed(1)} / 100 from completeness, uniqueness, validity, consistency and type conformity.</div>
              </div>
            </div>
            <div className="mt-4 space-y-3">
              {[
                ['Completeness', q.completeness], ['Uniqueness', q.uniqueness], ['Validity', q.validity], ['Consistency', q.consistency], ['Type conformity', q.type_conformity],
              ].map(([label, value]) => (
                <div key={String(label)}>
                  <div className="mb-1 flex items-center justify-between text-[11px]"><span className="text-sec">{label}</span><span className="font-medium tabular text-ink">{Number(value).toFixed(1)}</span></div>
                  <ProgressBar value={Number(value)} tone={Number(value) >= 90 ? 'ok' : Number(value) >= 70 ? 'warn' : 'bad'} />
                </div>
              ))}
            </div>
            <div className="mt-4 grid grid-cols-2 gap-2">
              <div className="rounded-lg border border-line/70 bg-bg/30 px-3 py-2"><div className="text-[10px] uppercase tracking-wider text-mut">Missing</div><div className="mt-0.5 text-sm font-semibold text-ink tabular">{formatPct(q.missing_pct)}</div></div>
              <div className="rounded-lg border border-line/70 bg-bg/30 px-3 py-2"><div className="text-[10px] uppercase tracking-wider text-mut">Duplicates</div><div className="mt-0.5 text-sm font-semibold text-ink tabular">{formatPct(q.duplicate_pct)}</div></div>
            </div>
            <Button className="mt-4 w-full" variant={profile.issues.length ? 'primary' : 'secondary'} onClick={profile.issues.length ? onOpenClean : onOpenQuality}>
              {profile.issues.length ? <><Wand2 className="h-4 w-4" /> Preview cleaning ({profile.issues.length} issues)</> : <><CheckCircle2 className="h-4 w-4" /> No cleaning suggested</>}
            </Button>
            <p className="mt-2 text-center text-[10.5px] leading-relaxed text-mut">Cleaning never overwrites data. It creates a new, immutable version.</p>
          </div>
        </Card>

        {/* Issues */}
        <Card>
          <CardHeader title="Top issues" subtitle={`${profile.issues.length} deterministic finding${profile.issues.length === 1 ? '' : 's'}`} icon={<AlertTriangle className="h-4 w-4" />} />
          <div className="space-y-2 px-4 pb-4">
            {profile.issues.length === 0 ? (
              <div className="flex items-center gap-2 rounded-lg border border-ok/20 bg-ok/[0.05] px-3 py-3 text-xs text-ok"><CheckCircle2 className="h-4 w-4" /> No quality issues detected.</div>
            ) : (
              profile.issues.slice(0, 4).map((issue) => (
                <button key={issue.issue_id} onClick={onOpenQuality} className="flex w-full items-start gap-2.5 rounded-lg border border-line/70 bg-bg/30 px-3 py-2.5 text-left transition hover:border-brand/30 hover:bg-elevated/60">
                  <Badge tone={SEVERITY_TONE[issue.severity] ?? 'neutral'} className="mt-0.5 shrink-0 capitalize">{issue.severity}</Badge>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-xs font-medium text-ink">{humanize(issue.category)}{issue.column ? ` · ${issue.column}` : ''}</span>
                    <span className="mt-0.5 block text-[11px] leading-snug text-mut">{issue.affected_rows.toLocaleString()} rows · {issue.suggested_action}</span>
                  </span>
                </button>
              ))
            )}
            {profile.issues.length > 4 && <button onClick={onOpenQuality} className="w-full pt-1 text-center text-[11px] font-medium text-brand hover:text-[#b9a2ff]">View all {profile.issues.length} issues →</button>}
          </div>
        </Card>

        {/* Suggestions */}
        <Card>
          <CardHeader title="Try asking" subtitle="Questions grounded in this dataset's columns" icon={<Sparkles className="h-4 w-4" />} action={<Button variant="ghost" size="sm" onClick={onSeeColumns} className="-mr-2">Columns</Button>} />
          <div className="flex flex-col gap-1.5 px-4 pb-4">
            {profile.suggestions.slice(0, 5).map((s) => (
              <button key={s} onClick={() => onAsk(s)} className="group flex items-center justify-between gap-2 rounded-lg border border-line/70 bg-bg/30 px-3 py-2.5 text-left text-xs text-sec transition hover:border-brand/35 hover:bg-brand/[0.06] hover:text-ink">
                <span>{s}</span>
                <ArrowRight className="h-3.5 w-3.5 shrink-0 text-mut transition group-hover:translate-x-0.5 group-hover:text-brand" />
              </button>
            ))}
          </div>
        </Card>
      </div>
    </div>
  )
}

/* --------------------------------- Columns --------------------------------- */

function ColumnsTab({ profile, selected, onSelect }: { profile: DatasetProfile; selected: string | null; onSelect: (name: string) => void }) {
  const column = profile.column_profiles.find((c) => c.name === selected) ?? profile.column_profiles[0] ?? null
  return (
    <div className="grid gap-5 lg:grid-cols-[300px_minmax(0,1fr)]">
      <Card className="h-fit overflow-hidden">
        <CardHeader title="Columns" subtitle={`${profile.columns} columns · ${profile.memory_bytes ? formatBytes(profile.memory_bytes) : 'in-memory'}`} icon={<Columns3 className="h-4 w-4" />} />
        <div className="scrollbar-thin max-h-[620px] space-y-1 overflow-y-auto px-2.5 pb-3">
          {profile.column_profiles.map((c) => (
            <button key={c.name} onClick={() => onSelect(c.name)} className={cn('flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left transition', selected === c.name ? 'border border-brand/25 bg-brandm/50' : 'border border-transparent hover:bg-elevated/70')}>
              <span className={cn('grid h-7 w-7 shrink-0 place-items-center rounded-md border text-[10px] font-bold uppercase', SEMANTIC_TONE[c.semantic_type] ?? SEMANTIC_TONE.text)}>{c.semantic_type === 'numeric' ? '#' : c.semantic_type === 'datetime' ? 'T' : 'A'}</span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-xs font-medium text-ink">{c.name}</span>
                <span className="mt-0.5 flex items-center gap-1.5 text-[10px] text-mut"><span>{c.semantic_type}</span>{c.missing_pct > 0 && <span className="text-warn">· {formatPct(c.missing_pct, 1)} missing</span>}{c.anomalies.length > 0 && <span className="text-warn">· {c.anomalies.length} flag{c.anomalies.length > 1 ? 's' : ''}</span>}</span>
              </span>
              {c.numeric && <span className="shrink-0 text-[10px] tabular text-mut">{formatNumber(c.numeric.mean, 1)}</span>}
            </button>
          ))}
        </div>
      </Card>
      {column ? <ColumnDetail column={column} totalRows={profile.rows} /> : <EmptyState title="No column selected" message="Pick a column to inspect its profile." />}
    </div>
  )
}

function ColumnDetail({ column, totalRows }: { column: ColumnProfile; totalRows: number }) {
  const histChart = useMemo(() => {
    if (!column.numeric || !column.histogram?.counts?.length) return null
    return { id: `${column.name}-hist`, type: 'histogram', title: `${column.name} distribution`, x_label: column.name, y_label: 'Frequency', data: column.histogram }
  }, [column])
  const topChart = useMemo(() => {
    if (column.numeric || !column.top_values?.length) return null
    return { id: `${column.name}-top`, type: 'bar', title: `Most frequent ${column.name} values`, x_label: column.name, y_label: 'Count', data: { labels: column.top_values.slice(0, 12).map((t) => t.value), values: column.top_values.slice(0, 12).map((t) => t.count) } }
  }, [column])

  const n = column.numeric
  return (
    <div className="min-w-0 space-y-5">
      <Card>
        <div className="flex flex-col gap-4 p-5 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-lg font-semibold tracking-[-0.02em] text-ink">{column.name}</h2>
              <span className={cn('rounded-full border px-2 py-0.5 text-[10px] font-medium', SEMANTIC_TONE[column.semantic_type] ?? SEMANTIC_TONE.text)}>{column.semantic_type}</span>
              <Badge tone="neutral">{column.dtype}</Badge>
            </div>
            <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-sec">
              <span><span className="text-mut">Non-null</span> {(n?.count ?? Math.round(totalRows * (1 - column.missing_pct / 100))).toLocaleString()}</span>
              <span><span className="text-mut">Missing</span> {column.missing_count.toLocaleString()} ({formatPct(column.missing_pct)})</span>
              <span><span className="text-mut">Unique</span> {column.unique_count.toLocaleString()} ({formatPct(column.unique_pct)})</span>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {column.missing_pct > 0 && <Badge tone="warn">{formatPct(column.missing_pct)} missing</Badge>}
            {column.anomalies.map((a) => <Badge key={a} tone="warn">{a}</Badge>)}
            {column.anomalies.length === 0 && column.missing_count === 0 && <Badge tone="ok" dot>Clean column</Badge>}
          </div>
        </div>
        {(column.anomalies.length > 0 || column.type_inconsistent > 0) && (
          <div className="mx-5 mb-4 flex items-start gap-2 rounded-lg border border-warn/20 bg-warn/[0.055] px-3 py-2 text-[11.5px] leading-relaxed text-warn/90">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>Detected {column.anomalies.join(', ') || 'type inconsistencies'}{column.type_inconsistent > 0 ? `; ${column.type_inconsistent} values do not match the inferred type.` : '.'}</span>
          </div>
        )}
      </Card>

      {n && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 xl:grid-cols-4">
            <MiniStat label="Mean" value={formatNumber(n.mean, 4)} />
            <MiniStat label="Median" value={formatNumber(n.median, 4)} />
            <MiniStat label="Std. deviation" value={formatNumber(n.std, 4)} />
            <MiniStat label="IQR" value={formatNumber(n.iqr, 4)} />
            <MiniStat label="Minimum" value={formatNumber(n.min, 4)} />
            <MiniStat label="Maximum" value={formatNumber(n.max, 4)} />
            <MiniStat label="Sum" value={formatNumber(n.sum, 4)} />
            <MiniStat label="Outliers (IQR)" value={formatNumber(n.outliers_iqr, 0)} tone={n.outliers_iqr > 0 ? 'warn' : undefined} />
            <MiniStat label="Q1" value={formatNumber(n.q1, 4)} />
            <MiniStat label="Q3" value={formatNumber(n.q3, 4)} />
            <MiniStat label="Skewness" value={formatNumber(n.skew, 3)} />
            <MiniStat label="Zeros / negatives" value={`${formatNumber(n.zeros, 0)} / ${formatNumber(n.negative, 0)}`} />
          </div>
          {histChart && (
            <Card>
              <CardHeader title="Distribution" subtitle={`Histogram of ${column.name} · ${n.count.toLocaleString()} non-null values`} icon={<BarChart3 className="h-4 w-4" />} />
              <div className="px-3 pb-3"><ChartViewer chart={histChart} height={280} /></div>
            </Card>
          )}
        </>
      )}

      {!n && column.datetime && (
        <Card>
          <CardHeader title="Time range" icon={<History className="h-4 w-4" />} />
          <div className="grid gap-3 px-5 pb-5 sm:grid-cols-3">
            <MiniStat label="Earliest" value={column.datetime.min} />
            <MiniStat label="Latest" value={column.datetime.max} />
            <MiniStat label="Parsed values" value={formatNumber(column.datetime.count, 0)} />
          </div>
        </Card>
      )}

      {!n && column.top_values.length > 0 && (
        <Card>
          <CardHeader title="Most frequent values" subtitle={`Top ${Math.min(12, column.top_values.length)} of ${column.unique_count.toLocaleString()} unique values`} icon={<BarChart3 className="h-4 w-4" />} />
          <div className="px-3 pb-4"><ChartViewer chart={topChart!} height={Math.max(220, column.top_values.slice(0, 12).length * 28 + 60)} /></div>
          <div className="flex flex-wrap gap-1.5 border-t border-line px-5 py-3">
            {column.top_values.slice(0, 12).map((t) => <Badge key={t.value} tone="neutral">{t.value} <span className="text-mut">· {formatNumber(t.count, 0)}</span></Badge>)}
          </div>
        </Card>
      )}

      <Card>
        <CardHeader title="Sample values" subtitle="First values read from the active version" icon={<Table2 className="h-4 w-4" />} />
        <div className="flex flex-wrap gap-1.5 px-5 pb-5">
          {column.sample_values.length === 0 ? <span className="text-xs text-mut">No sample values available.</span> : column.sample_values.map((v, i) => (
            <span key={i} className="rounded-md border border-line bg-bg/40 px-2 py-1 font-mono text-[11px] text-sec">{v === '' ? <span className="italic text-mut">empty</span> : String(v)}</span>
          ))}
        </div>
      </Card>
    </div>
  )
}

function MiniStat({ label, value, tone }: { label: string; value: string; tone?: 'warn' }) {
  return (
    <div className="rounded-xl border border-line bg-surface px-3.5 py-3">
      <div className="text-[10px] font-semibold uppercase tracking-[0.08em] text-mut">{label}</div>
      <div className={cn('mt-1 truncate text-[15px] font-semibold tabular text-ink', tone === 'warn' && 'text-warn')} title={String(value)}>{value}</div>
    </div>
  )
}

/* --------------------------------- Quality --------------------------------- */

function IssueCard({ issue, onClean, compact = false }: { issue: QualityIssue; onClean?: () => void; compact?: boolean }) {
  return (
    <div className="rounded-xl border border-line bg-surface p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex items-center gap-2">
          <Badge tone={SEVERITY_TONE[issue.severity] ?? 'neutral'} dot className="capitalize">{issue.severity} priority</Badge>
          <Badge tone="neutral">{humanize(issue.category)}</Badge>
          {issue.column && <span className="text-xs font-semibold text-ink">{issue.column}</span>}
        </div>
        <span className="text-[11px] text-mut tabular">{issue.affected_rows.toLocaleString()} rows · {formatPct(issue.affected_pct, 1)}</span>
      </div>
      <p className="mt-2.5 text-xs leading-relaxed text-sec">{issue.explanation}</p>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line/70 bg-bg/35 px-3 py-2">
        <div className="flex min-w-0 items-center gap-2 text-[11.5px] text-sec">
          <Wand2 className="h-3.5 w-3.5 shrink-0 text-brand" />
          <span className="truncate"><span className="text-mut">Suggested:</span> {issue.suggested_action}</span>
        </div>
        {onClean && <Button variant="ghost" size="sm" onClick={onClean} className="h-7 text-brand">Apply in cleaner <ArrowRight className="h-3 w-3" /></Button>}
      </div>
      {!compact && issue.preview && issue.preview.length > 0 && (
        <div className="scrollbar-thin mt-3 max-h-40 overflow-auto rounded-lg border border-line/60">
          <table className="w-full min-w-max text-left text-[11px]">
            <thead className="sticky top-0 bg-elevated"><tr>{Object.keys(issue.preview[0] as Record<string, any>).map((k) => <th key={k} className="border-b border-line px-2.5 py-1.5 font-medium text-mut">{k}</th>)}</tr></thead>
            <tbody>{issue.preview.slice(0, 8).map((row, i) => <tr key={i} className="border-b border-line/40 last:border-0">{Object.values(row as Record<string, any>).map((v, j) => <td key={j} className="max-w-[200px] truncate whitespace-nowrap px-2.5 py-1.5 text-sec">{v === null || v === undefined || v === '' ? <span className="italic text-warn/80">missing</span> : String(v)}</td>)}</tr>)}</tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function QualityTab({ profile, onOpenQuality, onOpenClean, onOpenColumns }: { profile: DatasetProfile; onOpenQuality: () => void; onOpenClean: () => void; onOpenColumns: () => void }) {
  const q = profile.quality
  const grouped = useMemo(() => {
    const map = new Map<string, QualityIssue[]>()
    profile.issues.forEach((i) => { map.set(i.category, [...(map.get(i.category) ?? []), i]) })
    return Array.from(map.entries())
  }, [profile.issues])
  const categories = [
    { label: 'Missing values', tone: 'warn', count: grouped.find(([k]) => k === 'missing_values')?.[1].length ?? 0, hint: 'Empty cells that bias aggregates.' },
    { label: 'Duplicates', tone: 'warn', count: grouped.find(([k]) => k === 'duplicates')?.[1].length ?? 0, hint: 'Repeated records that inflate counts.' },
    { label: 'Outliers', tone: 'warn', count: grouped.find(([k]) => k === 'outliers')?.[1].length ?? 0, hint: 'Values beyond IQR fences.' },
    { label: 'Constant / type', tone: 'info', count: profile.column_profiles.filter((c) => c.semantic_type === 'empty' || c.type_inconsistent > 0 || c.anomalies.includes('constant')).length, hint: 'Columns with one value or inconsistent types.' },
  ]
  return (
    <div className="space-y-5">
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_320px]">
        <Card>
          <CardHeader title="Quality findings" subtitle="Each finding has a deterministic rule, an affected row count and a reversible fix." icon={<ShieldCheck className="h-4 w-4" />} action={<Button size="sm" onClick={onOpenClean}><Wand2 className="h-3.5 w-3.5" /> Clean data</Button>} />
          <div className="flex flex-wrap gap-2 border-y border-line/70 px-4 py-3">
            {categories.map((c) => (
              <div key={c.label} className="flex items-center gap-2 rounded-lg border border-line/70 bg-bg/30 px-3 py-1.5 text-[11px]">
                <span className={cn('h-1.5 w-1.5 rounded-full', c.count > 0 ? 'bg-warn' : 'bg-ok')} />
                <span className="text-sec">{c.label}</span><span className="font-semibold text-ink tabular">{c.count}</span>
              </div>
            ))}
          </div>
          <div className="space-y-3 p-4">
            {profile.issues.length === 0 ? (
              <EmptyState icon={<CheckCircle2 className="h-5 w-5 text-ok" />} title="This dataset passes every quality rule" message="No missing values, duplicate rows, outliers or type inconsistencies were detected in the active version." />
            ) : (
              profile.issues.map((issue) => <IssueCard key={issue.issue_id} issue={issue} onClean={onOpenClean} />)
            )}
          </div>
        </Card>
        <div className="space-y-5">
          <Card>
            <CardHeader title="Score breakdown" icon={<BarChart3 className="h-4 w-4" />} action={<Button variant="ghost" size="sm" onClick={onOpenQuality} className="-mr-2 text-brand">Full report</Button>} />
            <div className="px-5 pb-5">
              <div className="flex items-center gap-4">
                <ScoreRing value={q.overall} size={70} stroke={5} tone={q.overall >= 90 ? 'ok' : q.overall >= 70 ? 'warn' : 'bad'} />
                <div><div className="text-sm font-semibold text-ink">{q.band}</div><div className="mt-0.5 text-[11px] text-mut">Deterministic, version-specific</div></div>
              </div>
              <div className="mt-4 space-y-3">
                {[['Completeness', q.completeness], ['Uniqueness', q.uniqueness], ['Validity', q.validity], ['Consistency', q.consistency], ['Type conformity', q.type_conformity]].map(([l, v]) => (
                  <div key={String(l)}><div className="mb-1 flex justify-between text-[11px]"><span className="text-sec">{l}</span><span className="tabular text-ink">{Number(v).toFixed(1)}</span></div><ProgressBar value={Number(v)} tone={Number(v) >= 90 ? 'ok' : Number(v) >= 70 ? 'warn' : 'bad'} /></div>
                ))}
              </div>
            </div>
          </Card>
          <Card>
            <CardHeader title="How scores work" icon={<Info className="h-4 w-4" />} />
            <div className="space-y-2.5 px-5 pb-5 text-[11.5px] leading-relaxed text-sec">
              <p><span className="font-medium text-ink">Completeness</span> is the share of cells that are present. <span className="font-medium text-ink">Uniqueness</span> penalises exact duplicate rows.</p>
              <p><span className="font-medium text-ink">Validity</span> measures numeric range and IQR outliers. <span className="font-medium text-ink">Consistency</span> measures mixed types and formatting.</p>
              <p>Every score is recomputed on the active version. Nothing is estimated or filled in by a language model.</p>
              <button onClick={onOpenColumns} className="inline-flex items-center gap-1 pt-1 text-[11.5px] font-medium text-brand hover:text-[#b9a2ff]">Inspect column profiles <ArrowRight className="h-3 w-3" /></button>
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}

/* --------------------------------- Versions --------------------------------- */

function VersionsTab({ query, dataset }: { query: any; dataset: Dataset }) {
  const versions = query.data?.items ?? []
  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_320px]">
      <Card>
        <CardHeader title="Version history" subtitle="Cleaning always creates a new version. Earlier versions remain intact." icon={<History className="h-4 w-4" />} action={<Badge tone="brand">Current v{dataset.current_version}</Badge>} />
        <div className="px-4 pb-5">
          {query.isLoading ? <LoadingBlock label="Loading versions…" className="m-3" /> : query.isError ? <ErrorBlock message={getErrorMessage(query.error)} onRetry={() => query.refetch()} className="m-3" /> : (
            <div className="relative ml-2 space-y-3 border-l border-line pl-5 pt-1">
              {versions.map((v: any) => {
                const current = v.version_number === dataset.current_version
                return (
                  <div key={v.version_id} className="relative rounded-xl border border-line bg-surface p-4">
                    <span className={cn('absolute -left-[27px] top-5 h-3 w-3 rounded-full border-2 border-bg', current ? 'bg-brand' : 'bg-line')} />
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-semibold text-ink">v{v.version_number}</span>
                        <span className="text-xs text-sec">{v.label}</span>
                        {current && <Badge tone="brand" dot>Active</Badge>}
                        {v.version_number === 1 && <Badge tone="neutral">Original</Badge>}
                      </div>
                      <span className="text-[11px] text-mut">{formatDateTime(v.created_at)}</span>
                    </div>
                    <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11.5px] text-sec">
                      <span><span className="text-mut">Rows</span> {v.rows.toLocaleString()}</span>
                      <span><span className="text-mut">Columns</span> {v.columns}</span>
                      <span><span className="text-mut">Size</span> {formatBytes(v.file_size_bytes)}</span>
                      <span className="truncate"><span className="text-mut">Source</span> {v.source_filename}</span>
                    </div>
                    {v.note && <p className="mt-2.5 rounded-lg border border-line/60 bg-bg/35 px-3 py-2 text-[11px] leading-relaxed text-mut">{v.note}</p>}
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </Card>
      <Card className="h-fit">
        <CardHeader title="Immutability guarantee" icon={<ShieldCheck className="h-4 w-4" />} />
        <div className="space-y-3 px-5 pb-5 text-xs leading-relaxed text-sec">
          <p>Each version stores its own CSV, profile, quality score and lineage. The original upload is never overwritten.</p>
          <div className="rounded-lg border border-ok/20 bg-ok/[0.05] p-3 text-[11.5px] text-ok/90">
            <div className="flex items-center gap-1.5 font-semibold"><CheckCircle2 className="h-3.5 w-3.5" /> Original v1 preserved</div>
            <p className="mt-1 text-ok/75">Cleaning previews expire and require explicit approval before a new version is created.</p>
          </div>
          <div className="rounded-lg border border-line/70 bg-bg/35 p-3 text-[11px] text-mut">
            Analyses record the dataset version they ran on, so a verification result always points to the exact data used.
          </div>
        </div>
      </Card>
    </div>
  )
}

/* --------------------------------- Quality Drawer --------------------------------- */

function QualityDrawer({ open, onOpenChange, profile, datasetName, onClean }: { open: boolean; onOpenChange: (v: boolean) => void; profile: DatasetProfile | null; datasetName: string; onClean: () => void }) {
  return (
    <Drawer
      open={open} onOpenChange={onOpenChange} title="Quality report" description={`${datasetName} · active version`}
      footer={profile && <><Button variant="ghost" onClick={() => onOpenChange(false)}>Close</Button><Button onClick={onClean}><Wand2 className="h-4 w-4" /> Open cleaner</Button></>}
    >
      {!profile ? <LoadingBlock /> : (
        <div className="space-y-5">
          <div className="flex items-center gap-4 rounded-xl border border-line bg-surface p-4">
            <ScoreRing value={profile.quality.overall} size={72} stroke={5} tone={profile.quality.overall >= 90 ? 'ok' : profile.quality.overall >= 70 ? 'warn' : 'bad'} />
            <div>
              <div className="text-base font-semibold text-ink">{profile.quality.band} quality</div>
              <div className="mt-1 text-xs leading-relaxed text-sec">{profile.rows.toLocaleString()} rows · {profile.columns} columns · {profile.issues.length} findings</div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                <Badge tone="bad">{profile.quality.issue_counts.high} high</Badge>
                <Badge tone="warn">{profile.quality.issue_counts.medium} medium</Badge>
                <Badge tone="info">{profile.quality.issue_counts.low} low</Badge>
              </div>
            </div>
          </div>
          <section>
            <h4 className="mb-2 text-[11px] font-semibold uppercase tracking-[0.1em] text-mut">Dimensions</h4>
            <div className="space-y-3 rounded-xl border border-line bg-surface p-4">
              {[['Completeness', profile.quality.completeness], ['Uniqueness', profile.quality.uniqueness], ['Validity', profile.quality.validity], ['Consistency', profile.quality.consistency], ['Type conformity', profile.quality.type_conformity]].map(([l, v]) => (
                <div key={String(l)}><div className="mb-1 flex justify-between text-xs"><span className="text-sec">{l}</span><span className="tabular font-medium text-ink">{Number(v).toFixed(1)}</span></div><ProgressBar value={Number(v)} tone={Number(v) >= 90 ? 'ok' : Number(v) >= 70 ? 'warn' : 'bad'} /></div>
              ))}
            </div>
          </section>
          <section>
            <h4 className="mb-2 text-[11px] font-semibold uppercase tracking-[0.1em] text-mut">Findings ({profile.issues.length})</h4>
            <div className="space-y-3">{profile.issues.length === 0 ? <div className="rounded-xl border border-ok/20 bg-ok/[0.05] p-4 text-xs text-ok">No issues detected in this version.</div> : profile.issues.map((i) => <IssueCard key={i.issue_id} issue={i} compact />)}</div>
          </section>
          <p className="flex items-start gap-2 rounded-xl border border-line/70 bg-bg/35 p-3 text-[11px] leading-relaxed text-mut"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0" /> Quality rules run locally and deterministically. Warnings in analyses come from this same rule set.</p>
        </div>
      )}
    </Drawer>
  )
}

/* --------------------------------- Cleaning modal --------------------------------- */

function CleaningModal({ open, onOpenChange, dataset, profile, onApplied }: { open: boolean; onOpenChange: (v: boolean) => void; dataset: Dataset; profile: DatasetProfile | null; onApplied: (result: any) => void }) {
  const [selected, setSelected] = useState<Record<string, boolean>>({})
  const [preview, setPreview] = useState<any | null>(null)
  const [previewing, setPreviewing] = useState(false)
  const [applying, setApplying] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (open && profile) {
      const next: Record<string, boolean> = {}
      profile.issues.forEach((i) => { if (i.operation && Object.keys(i.operation).length) next[i.issue_id] = true })
      setSelected(next); setPreview(null); setError(null)
    }
  }, [open, profile])

  const issues = profile?.issues ?? []
  const chosen = issues.filter((i) => selected[i.issue_id])
  const ops = chosen.map((i) => i.operation)

  const toggle = (id: string) => { setSelected((s) => ({ ...s, [id]: !s[id] })); setPreview(null); setError(null) }

  const runPreview = async () => {
    if (!ops.length) { setError('Select at least one cleaning operation.'); return }
    setPreviewing(true); setError(null)
    try {
      const res = await api.cleanPreview(dataset.dataset_id, ops)
      setPreview(res)
    } catch (err) { setError(getErrorMessage(err)) } finally { setPreviewing(false) }
  }

  const apply = async () => {
    if (!preview) return
    setApplying(true); setError(null)
    try {
      const res = await api.cleanApply(dataset.dataset_id, preview.preview_id)
      onApplied(res)
    } catch (err) { setError(getErrorMessage(err)); setPreview(null) } finally { setApplying(false) }
  }

  return (
    <Modal
      open={open} onOpenChange={onOpenChange} size="xl"
      title="Clean dataset" description="Choose operations, preview the exact before/after metrics, then approve. A new immutable version is created — v1 and earlier versions stay untouched."
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={applying}>Cancel</Button>
          <Button variant="secondary" loading={previewing} disabled={!ops.length || applying || (!!preview && preview.operations.length === ops.length && previewing)} onClick={runPreview}><Search className="h-4 w-4" /> {preview ? 'Refresh preview' : 'Preview changes'}</Button>
          <Button loading={applying} disabled={!preview || previewing} onClick={apply}><Check className="h-4 w-4" /> Apply as v{dataset.current_version + 1}</Button>
        </>
      }
    >
      {error && <div className="mb-4 flex items-start gap-2 rounded-lg border border-bad/30 bg-bad/[0.07] px-3 py-2.5 text-xs text-bad"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" /> {error}</div>}
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,0.95fr)]">
        <div>
          <div className="mb-2 flex items-center justify-between">
            <h4 className="text-[11px] font-semibold uppercase tracking-[0.1em] text-mut">Operations ({chosen.length} of {issues.length} selected)</h4>
            <div className="flex gap-1.5">
              <button className="text-[11px] text-brand hover:text-[#b9a2ff]" onClick={() => { const all: Record<string, boolean> = {}; issues.forEach((i) => { all[i.issue_id] = true }); setSelected(all); setPreview(null); setError(null) }}>Select all</button>
              <span className="text-mut">·</span>
              <button className="text-[11px] text-sec hover:text-ink" onClick={() => { setSelected({}); setPreview(null); setError(null) }}>Clear</button>
            </div>
          </div>
          {issues.length === 0 ? <EmptyState icon={<CheckCircle2 className="h-5 w-5 text-ok" />} title="Nothing to clean" message="This version has no rule-based quality issues." className="min-h-[220px]" /> : (
            <div className="scrollbar-thin max-h-[430px] space-y-2 overflow-y-auto pr-1">
              {issues.map((issue) => {
                const active = !!selected[issue.issue_id]
                return (
                  <button key={issue.issue_id} onClick={() => toggle(issue.issue_id)} className={cn('flex w-full items-start gap-3 rounded-xl border p-3 text-left transition', active ? 'border-brand/35 bg-brand/[0.07]' : 'border-line bg-surface hover:border-[#443c5b]')} role="checkbox" aria-checked={active}>
                    <span className={cn('mt-0.5 grid h-4.5 w-4.5 shrink-0 place-items-center rounded-[5px] border transition', active ? 'border-brand bg-brand text-[#100d1c]' : 'border-line bg-bg')}>{active && <Check className="h-3 w-3" strokeWidth={3} />}</span>
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-center gap-1.5">
                        <Badge tone={SEVERITY_TONE[issue.severity] ?? 'neutral'} className="capitalize">{issue.severity}</Badge>
                        <span className="text-xs font-semibold text-ink">{humanize(issue.category)}{issue.column ? ` · ${issue.column}` : ''}</span>
                        <span className="text-[10.5px] text-mut">{issue.affected_rows.toLocaleString()} rows</span>
                      </span>
                      <span className="mt-1 block text-[11.5px] leading-relaxed text-sec">{issue.explanation}</span>
                      <span className="mt-1.5 inline-flex items-center gap-1 rounded-md border border-line/70 bg-bg/40 px-2 py-0.5 text-[10.5px] text-sec"><Wand2 className="h-3 w-3 text-brand" /> {issue.suggested_action}</span>
                    </span>
                  </button>
                )
              })}
            </div>
          )}
          <p className="mt-3 flex items-start gap-2 text-[11px] leading-relaxed text-mut"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0" /> Preview creates a pending cleaning record. Apply requires that same preview and fails if the dataset version changes first.</p>
        </div>

        <div className="rounded-xl border border-line bg-surface">
          <div className="flex items-center justify-between border-b border-line px-4 py-3">
            <h4 className="text-[11px] font-semibold uppercase tracking-[0.1em] text-mut">Before / after preview</h4>
            {preview && <Badge tone="warn">Pending approval</Badge>}
          </div>
          {!preview ? (
            <div className="flex min-h-[300px] flex-col items-center justify-center gap-3 p-8 text-center">
              <div className="grid h-11 w-11 place-items-center rounded-xl border border-line bg-elevated text-brand"><Wand2 className="h-5 w-5" /></div>
              <div><div className="text-sm font-semibold text-ink">Nothing has changed yet</div><p className="mx-auto mt-1 max-w-xs text-xs leading-relaxed text-sec">Select operations and click <span className="font-medium text-sec">Preview changes</span> to see the exact row and cell counts before and after cleaning.</p></div>
            </div>
          ) : (
            <div className="space-y-4 p-4">
              <div className="grid grid-cols-2 gap-2.5">
                <BeforeAfterCard label="Rows" before={preview.before.rows} after={preview.after.rows} />
                <BeforeAfterCard label="Missing cells" before={preview.before.missing_cells} after={preview.after.missing_cells} />
                <BeforeAfterCard label="Duplicate rows" before={preview.before.duplicate_rows} after={preview.after.duplicate_rows} />
                <BeforeAfterCard label="Columns" before={preview.before.columns} after={preview.after.columns} />
              </div>
              <div>
                <div className="mb-2 text-[11px] font-semibold uppercase tracking-[0.08em] text-mut">Planned operations</div>
                <div className="space-y-1.5">
                  {preview.operations.map((op: any, i: number) => (
                    <div key={i} className="flex items-center justify-between gap-2 rounded-lg border border-line/70 bg-bg/35 px-3 py-2 text-[11.5px]">
                      <span className="min-w-0 truncate text-sec"><span className="font-medium text-ink">{humanize(op.operation)}</span>{op.column ? ` · ${op.column}` : ''}{op.method ? ` (${op.method})` : ''}</span>
                      <span className="shrink-0 tabular text-mut">{op.affected_rows} row{op.affected_rows === 1 ? '' : 's'}</span>
                    </div>
                  ))}
                </div>
              </div>
              <div className="rounded-lg border border-brand/20 bg-brand/[0.055] px-3 py-2.5 text-[11px] leading-relaxed text-sec">
                Applying creates <span className="font-semibold text-ink">v{preview.expected_new_version}</span> with {preview.after.rows.toLocaleString()} rows. The current version remains available in history.
              </div>
            </div>
          )}
        </div>
      </div>
    </Modal>
  )
}

function BeforeAfterCard({ label, before, after }: { label: string; before: number; after: number }) {
  const delta = after - before
  return (
    <div className="rounded-lg border border-line/70 bg-bg/35 p-3">
      <div className="text-[10px] font-semibold uppercase tracking-[0.08em] text-mut">{label}</div>
      <div className="mt-1.5 flex items-baseline gap-2">
        <span className="text-xs text-mut line-through tabular">{before.toLocaleString()}</span>
        <ArrowRight className="h-3 w-3 text-mut" />
        <span className="text-lg font-semibold text-ink tabular">{after.toLocaleString()}</span>
      </div>
      <div className={cn('mt-0.5 text-[10.5px]', delta === 0 ? 'text-mut' : delta < 0 ? 'text-ok' : 'text-warn')}>{delta === 0 ? 'unchanged' : `${delta > 0 ? '+' : ''}${delta.toLocaleString()}`}</div>
    </div>
  )
}

/* --------------------------------- Sample modal --------------------------------- */

const SAMPLE_ICONS: Record<string, string> = { sales: '📈', customer_cleanup: '🧹', students: '🎓', retail: '🛍️', support_tickets: '🎫', marketing: '📣', hr_attrition: '👥', inventory: '📦', energy: '⚡' }

function SampleModal({ open, onOpenChange, onLoaded }: { open: boolean; onOpenChange: (v: boolean) => void; onLoaded: (d: Dataset) => void }) {
  const queryClient = useQueryClient()
  const [loading, setLoading] = useState<string | null>(null)
  const samplesQuery = useQuery({ queryKey: ['samples'], queryFn: api.samples, enabled: open })
  const load = async (key: string) => {
    setLoading(key)
    try {
      const ds = await api.loadSample(key)
      queryClient.setQueryData(['datasets', 'all'], (old: any) => old && !old.items.some((d: Dataset) => d.dataset_id === ds.dataset_id) ? { ...old, items: [ds, ...old.items], total: old.total + 1 } : old)
      queryClient.invalidateQueries({ queryKey: ['datasets'] })
      toast.success('Synthetic sample loaded', `${ds.name} · ${ds.rows.toLocaleString()} rows · quality profiling is ready.`)
      onLoaded(ds)
    } catch (err) { toast.error('Could not load sample', getErrorMessage(err)) } finally { setLoading(null) }
  }
  return (
    <Modal open={open} onOpenChange={onOpenChange} title="Load a sample dataset" description="Every sample is synthetic and generated locally. Loading one creates a new dataset; existing datasets stay untouched." size="lg" footer={<Button variant="secondary" onClick={() => onOpenChange(false)}>Close</Button>}>
      {samplesQuery.isLoading ? <LoadingBlock label="Loading sample catalog…" /> : samplesQuery.isError ? <ErrorBlock message={getErrorMessage(samplesQuery.error)} onRetry={() => samplesQuery.refetch()} /> : (
        <div className="grid gap-3 sm:grid-cols-2">
          {(samplesQuery.data?.items ?? []).map((s) => (
            <div key={s.key} className="flex flex-col rounded-xl border border-line bg-surface p-4 transition hover:border-brand/35">
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <span className="grid h-9 w-9 place-items-center rounded-lg border border-line bg-elevated text-base">{SAMPLE_ICONS[s.key] ?? '🗂️'}</span>
                  <div><div className="text-sm font-semibold text-ink">{s.name}</div><div className="text-[10px] font-medium uppercase tracking-wider text-brand">Synthetic sample</div></div>
                </div>
              </div>
              <p className="mt-3 flex-1 text-xs leading-relaxed text-sec">{s.description}</p>
              <Button variant="secondary" size="sm" className="mt-3 w-full" loading={loading === s.key} disabled={!!loading && loading !== s.key} onClick={() => load(s.key)}>
                {loading === s.key ? 'Generating & profiling…' : 'Load sample'} <ArrowRight className="h-3.5 w-3.5" />
              </Button>
            </div>
          ))}
        </div>
      )}
    </Modal>
  )
}

/* --------------------------------- Upload modal --------------------------------- */

function UploadModal({ open, onOpenChange, onUploaded }: { open: boolean; onOpenChange: (v: boolean) => void; onUploaded: (d: Dataset) => void }) {
  const queryClient = useQueryClient()
  const statusQuery = useQuery({ queryKey: ['system', 'status'], queryFn: api.status })
  const maxMb = statusQuery.data?.limits?.max_upload_mb ?? 25
  const [file, setFile] = useState<File | null>(null)
  const [name, setName] = useState('')
  const [dragOver, setDragOver] = useState(false)
  const [progress, setProgress] = useState(0)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const abortRef = useRef<AbortController | null>(null)

  useEffect(() => { if (!open) { setFile(null); setName(''); setProgress(0); setUploading(false); setError(null); setDragOver(false) } }, [open])

  const pick = (f: File | null | undefined) => {
    setError(null)
    if (!f) return
    const ext = f.name.toLowerCase().split('.').pop() ?? ''
    if (!['csv', 'xlsx', 'xls'].includes(ext)) { setError('Unsupported file type. Upload a .csv, .xlsx or .xls file.'); return }
    if (f.size > maxMb * 1024 * 1024) { setError(`File is too large. The limit is ${maxMb} MB.`); return }
    if (f.size === 0) { setError('This file is empty.'); return }
    setFile(f); if (!name) setName(f.name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' '))
  }

  const submit = async () => {
    if (!file) { setError('Choose a file first.'); return }
    setUploading(true); setError(null); setProgress(0)
    const controller = new AbortController(); abortRef.current = controller
    try {
      const ds = await api.uploadDataset(file, (p) => setProgress(p), controller.signal, name.trim() || undefined)
      queryClient.setQueryData(['datasets', 'all'], (old: any) => old && !old.items.some((d: Dataset) => d.dataset_id === ds.dataset_id) ? { ...old, items: [ds, ...old.items], total: old.total + 1 } : old)
      toast.success('Dataset uploaded', `${ds.name} · ${ds.rows.toLocaleString()} rows and ${ds.columns} columns were profiled locally.`)
      onUploaded(ds)
    } catch (err: any) {
      if (err?.code === 'ERR_CANCELED') { setError('Upload cancelled.'); setProgress(0) } else setError(getErrorMessage(err))
    } finally { setUploading(false); abortRef.current = null }
  }

  return (
    <Modal
      open={open} onOpenChange={(v) => { if (uploading) return; onOpenChange(v) }} title="Upload a dataset"
      description={`CSV, XLSX or XLS up to ${maxMb} MB. Files are parsed, profiled and stored locally — nothing is sent to a third party.`}
      footer={<><Button variant="ghost" onClick={() => { if (uploading) { abortRef.current?.abort() } else onOpenChange(false) }}>{uploading ? 'Cancel upload' : 'Cancel'}</Button><Button loading={uploading} disabled={!file} onClick={submit}><FileUp className="h-4 w-4" /> {uploading ? 'Uploading…' : 'Upload & profile'}</Button></>}
    >
      <div
        onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => { e.preventDefault(); setDragOver(false); pick(e.dataTransfer.files?.[0]) }}
        onClick={() => !uploading && inputRef.current?.click()}
        className={cn('flex cursor-pointer flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed px-6 py-10 text-center transition', dragOver ? 'border-brand bg-brand/[0.08]' : 'border-line bg-bg/30 hover:border-brand/45 hover:bg-brand/[0.035]', uploading && 'pointer-events-none opacity-70')}
        role="button" tabIndex={0} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') inputRef.current?.click() }} aria-label="Choose a file to upload"
      >
        <input ref={inputRef} type="file" accept=".csv,.xlsx,.xls" className="hidden" onChange={(e) => pick(e.target.files?.[0])} />
        <div className="grid h-12 w-12 place-items-center rounded-xl border border-line bg-elevated text-brand"><UploadCloud className="h-6 w-6" /></div>
        <div><div className="text-sm font-semibold text-ink">{dragOver ? 'Drop to select the file' : 'Drop a file here, or click to browse'}</div><p className="mt-1 text-xs text-sec">First row must contain column names. Maximum {maxMb} MB.</p></div>
        <div className="flex gap-1.5"><Badge tone="neutral">.csv</Badge><Badge tone="neutral">.xlsx</Badge><Badge tone="neutral">.xls</Badge></div>
      </div>

      {file && (
        <div className="mt-4 rounded-xl border border-line bg-surface p-3.5">
          <div className="flex items-center gap-3">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-brandm/70 text-[#cdbdff]"><FileSpreadsheet className="h-4 w-4" /></span>
            <div className="min-w-0 flex-1"><div className="truncate text-xs font-semibold text-ink">{file.name}</div><div className="text-[11px] text-mut">{formatBytes(file.size)} · {file.name.split('.').pop()?.toUpperCase()}</div></div>
            {!uploading && <button onClick={() => { setFile(null); setProgress(0) }} className="rounded p-1 text-mut hover:text-ink" aria-label="Remove file"><X className="h-4 w-4" /></button>}
          </div>
          {uploading && (
            <div className="mt-3">
              <div className="mb-1 flex justify-between text-[11px] text-sec"><span>Uploading and profiling…</span><span className="tabular">{progress}%</span></div>
              <ProgressBar value={progress} tone="brand" />
              <p className="mt-1.5 text-[10.5px] text-mut">Large files take a few seconds to profile after the upload completes.</p>
            </div>
          )}
        </div>
      )}

      <div className="mt-4">
        <label className="mb-1.5 block text-[11px] font-medium text-sec" htmlFor="dataset-name">Display name <span className="text-mut">(optional)</span></label>
        <input id="dataset-name" value={name} onChange={(e) => setName(e.target.value)} disabled={uploading} placeholder="e.g. Q4 sales extract" className="h-10 w-full rounded-lg border border-line bg-bg/50 px-3 text-sm text-ink transition focus:border-brand/55 disabled:opacity-60" />
      </div>
      {error && <div className="mt-3 flex items-start gap-2 rounded-lg border border-bad/30 bg-bad/[0.07] px-3 py-2.5 text-xs leading-relaxed text-bad"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" /> {error}</div>}
    </Modal>
  )
}
