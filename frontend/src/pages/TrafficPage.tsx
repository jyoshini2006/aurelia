import { useEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CircleMarker, MapContainer, Popup, TileLayer, Tooltip, useMap } from 'react-leaflet'
import {
  Activity, AlertTriangle, ArrowDownRight, ArrowUpRight, Clock, Compass, Gauge, Info, Map as MapIcon, MapPin, Radio, RefreshCw,
  ShieldAlert, Signal, Timer, TrendingDown, TrendingUp, Wifi, Wind, Zap,
} from 'lucide-react'
import { api, getErrorMessage } from '../lib/api'
import { cn, formatDateTime, formatNumber, formatPct, humanize } from '../lib/format'
import type { TrafficForecast, TrafficSensor } from '../lib/types'
import ChartViewer from '../components/ChartViewer'
import TrustBadge from '../components/TrustBadge'
import { Badge, Button, Card, CardHeader, ErrorBlock, KeyValue, LoadingBlock, ProgressBar, ScoreRing, Segmented, Skeleton } from '../components/ui'

const CONGESTION: Record<string, { label: string; color: string; chip: 'ok' | 'warn' | 'bad'; hex: string }> = {
  free_flow: { label: 'Free flow', color: 'text-ok', chip: 'ok', hex: '#35C981' },
  moderate: { label: 'Moderate', color: 'text-warn', chip: 'warn', hex: '#EAB34C' },
  severe: { label: 'Severe', color: 'text-bad', chip: 'bad', hex: '#EF6675' },
}
function bandFromLabel(label?: string): string {
  const s = (label || '').toLowerCase()
  if (s.includes('severe')) return 'severe'
  if (s.includes('moderate')) return 'moderate'
  return 'free_flow'
}
function bandMeta(key?: string) {
  return CONGESTION[key ?? 'free_flow'] ?? CONGESTION.free_flow
}

const HORIZON_OPTIONS: { value: 15 | 30 | 60; label: string }[] = [
  { value: 15, label: '15 min' }, { value: 30, label: '30 min' }, { value: 60, label: '60 min' },
]

export default function TrafficPage() {
  const queryClient = useQueryClient()
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [horizon, setHorizon] = useState<15 | 30 | 60>(30)
  const [hours, setHours] = useState(24)
  const [historyMetric, setHistoryMetric] = useState<'speed' | 'volume'>('speed')

  const summaryQuery = useQuery({ queryKey: ['traffic', 'summary'], queryFn: api.trafficSummary, refetchInterval: 120_000 })
  const sensorsQuery = useQuery({ queryKey: ['traffic', 'sensors'], queryFn: () => api.trafficSensors(), refetchInterval: 120_000 })
  const sensors: TrafficSensor[] = sensorsQuery.data?.items ?? []
  const summary = summaryQuery.data

  useEffect(() => {
    if (!sensors.length) return
    if (!selectedId || !sensors.some((s) => s.sensor_id === selectedId)) {
      setSelectedId(sensors.find((s) => s.sensor_id === 'SEN-001')?.sensor_id ?? sensors[0].sensor_id)
    }
  }, [sensors, selectedId])

  const selected = sensors.find((s) => s.sensor_id === selectedId) ?? null
  const interval = hours > 48 ? '1h' : '15m'

  const historyQuery = useQuery({
    queryKey: ['traffic', 'history', selectedId, hours, interval],
    queryFn: () => api.trafficHistory(selectedId!, hours, interval),
    enabled: !!selectedId,
  })
  const history = historyQuery.data

  const forecastQuery = useQuery({
    queryKey: ['traffic', 'forecast', selectedId, horizon],
    queryFn: () => api.trafficForecast(selectedId!, horizon),
    enabled: !!selectedId,
    staleTime: 45_000,
    retry: 1,
  })
  const forecast: TrafficForecast | null = forecastQuery.data ?? null

  const historyChart = useMemo(() => {
    if (!history?.items?.length) return null
    const isSpeed = historyMetric === 'speed'
    return {
      id: 'traffic-history', type: 'line', title: isSpeed ? 'Recorded speed' : 'Recorded traffic volume', x_label: 'Time', y_label: isSpeed ? 'Speed (km/h)' : 'Volume (veh/h)',
      data: {
        series: [{ name: isSpeed ? 'Recorded speed' : 'Recorded volume', x: history.items.map((i) => i.timestamp), y: history.items.map((i) => (isSpeed ? i.speed_kmh : i.volume_vph)) }],
      },
      description: `Simulated historical observations · ${history.interval === '1h' ? 'hourly averages' : '15-minute slots'} · ${history.items.length.toLocaleString()} points shown.`,
    }
  }, [history, historyMetric])

  const forecastChart = useMemo(() => {
    if (!forecast) return null
    const c = forecast.chart
    const intervalSeries: any[] = []
    if (c.forecast?.length) {
      intervalSeries.push({ name: 'Lower 95%', x: c.forecast.map((p) => p.timestamp), y: c.forecast.map((p) => p.lower) })
      intervalSeries.push({ name: 'Upper 95%', x: c.forecast.map((p) => p.timestamp), y: c.forecast.map((p) => p.upper) })
    }
    const baselinePoints = [...(c.holdout_baseline ?? []), ...(c.baseline_future ?? [])].sort((a, b) => +new Date(a.timestamp) - +new Date(b.timestamp))
    const series: any[] = [
      { name: 'Recorded history', x: c.history.map((p) => p.timestamp), y: c.history.map((p) => p.speed_kmh) },
      { name: 'Holdout actual', x: c.holdout_actual.map((p) => p.timestamp), y: c.holdout_actual.map((p) => p.speed_kmh) },
      { name: 'Holdout predicted', x: c.holdout_predicted.map((p) => p.timestamp), y: c.holdout_predicted.map((p) => p.speed_kmh) },
      { name: 'Baseline (naive)', x: baselinePoints.map((p) => p.timestamp), y: baselinePoints.map((p) => p.speed_kmh) },
      ...intervalSeries,
      { name: 'Forecast (simulated)', x: c.forecast.map((p) => p.timestamp), y: c.forecast.map((p) => p.speed_kmh) },
    ].filter((s) => s.x.length > 0)
    return {
      id: 'traffic-forecast', type: 'line', title: 'Actual vs predicted speed', x_label: 'Time', y_label: 'Speed (km/h)',
      data: { series, forecast_start: c.forecast_start },
      description: c.note || 'History and holdout are recorded simulated observations. Points after the forecast start are predictions with 95% intervals, not observed values.',
    }
  }, [forecast])

  if (summaryQuery.isLoading || sensorsQuery.isLoading) return <TrafficSkeleton />
  if (summaryQuery.isError || sensorsQuery.isError) return <ErrorBlock title="Traffic monitor is unavailable" message={getErrorMessage(summaryQuery.error ?? sensorsQuery.error)} onRetry={() => { summaryQuery.refetch(); sensorsQuery.refetch() }} />
  if (!summary || sensors.length === 0) return <ErrorBlock title="No traffic data" message="The simulated traffic dataset has not been seeded. Restart the backend to bootstrap it." />

  const latestBand = bandMeta(selected?.latest?.congestion)

  return (
    <div className="space-y-5">
      {/* Sample notice */}
      <div className="flex flex-col gap-2.5 rounded-xl border border-info/20 bg-info/[0.05] px-4 py-3 text-xs leading-relaxed text-sec sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-2.5">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-info" />
          <span><span className="font-semibold text-ink">Simulated sample dataset.</span> {summary.notice || 'This is a synthetic historical traffic sample, not live road data.'} Eight sensors · 14 days · 15-minute steps · {summary.observation_count.toLocaleString()} observations.</span>
        </div>
        <Badge tone="info" className="shrink-0 self-start sm:self-center"><Radio className="h-3 w-3" /> Not live data</Badge>
      </div>

      {/* Summary cards */}
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <TrafficStat icon={<Wifi className="h-4 w-4" />} label="Active sensors" value={`${summary.active_sensors} / ${summary.total_sensors}`} caption={`${formatNumber(summary.observation_count, 0)} simulated observations`} />
        <TrafficStat icon={<Gauge className="h-4 w-4" />} label="Average recorded speed" value={summary.average_recorded_speed_kmh != null ? `${formatNumber(summary.average_recorded_speed_kmh, 1)} km/h` : '—'} caption="Across the whole sample period" />
        <TrafficStat icon={<Activity className="h-4 w-4" />} label="Average traffic volume" value={summary.average_traffic_volume_vph != null ? `${formatNumber(summary.average_traffic_volume_vph, 0)} veh/h` : '—'} caption="Recorded hourly flow rate" />
        <TrafficStat icon={<AlertTriangle className="h-4 w-4" />} label="Congested sensors · latest" value={formatNumber(summary.congestion_observations, 0)} caption={`${formatNumber(summary.congestion_share_pct, 1)}% of sensors below 35 km/h at latest reading`} tone="warn" />
      </div>

      {/* Map + sensor list */}
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.7fr)_minmax(320px,1fr)]">
        <Card className="overflow-hidden">
          <CardHeader
            title="Sensor network" subtitle="Chennai region · simulated detectors · select a sensor on the map or in the list" icon={<MapIcon className="h-4 w-4" />}
            action={
              <div className="hidden items-center gap-3 text-[10.5px] text-mut sm:flex">
                {Object.entries(CONGESTION).map(([k, v]) => <span key={k} className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: v.hex }} />{v.label}</span>)}
              </div>
            }
          />
          <div className="relative mx-4 mb-4 overflow-hidden rounded-xl border border-line">
            <MapContainer center={[13.01, 80.22]} zoom={12} scrollWheelZoom={false} className="grid-lines h-[300px] w-full sm:h-[390px]" attributionControl>
              <TileLayer
                url="https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}"
                attribution='Tiles &copy; Esri &mdash; Esri, DeLorme, NAVTEQ'
              />
              <MapFocus sensor={selected} />
              {sensors.map((s) => {
                const meta = bandMeta(s.latest?.congestion)
                const active = s.sensor_id === selectedId
                return (
                  <CircleMarker
                    key={s.sensor_id}
                    center={[s.latitude, s.longitude]}
                    radius={active ? 12 : 9}
                    pathOptions={{ color: active ? '#ffffff' : '#0B0A12', weight: active ? 3 : 2, fillColor: meta.hex, fillOpacity: 0.92 }}
                    eventHandlers={{ click: () => setSelectedId(s.sensor_id) }}
                  >
                    <Tooltip direction="top" offset={[0, -8]} opacity={1} permanent={active}>{s.road_name}</Tooltip>
                    <Popup>
                      <div className="min-w-[190px]">
                        <div className="text-[13px] font-semibold text-ink">{s.road_name}</div>
                        <div className="mt-0.5 text-[10.5px] text-mut">{s.sensor_id} · {s.region}</div>
                        <div className="mt-2 flex items-center justify-between gap-3 text-[12px]"><span className="text-mut">Latest speed</span><span className="font-semibold text-ink tabular">{s.latest ? `${formatNumber(s.latest.speed_kmh, 1)} km/h` : '—'}</span></div>
                        <div className="mt-1 flex items-center justify-between gap-3 text-[12px]"><span className="text-mut">Volume</span><span className="font-semibold text-ink tabular">{s.latest ? `${formatNumber(s.latest.volume_vph, 0)} veh/h` : '—'}</span></div>
                        <div className="mt-1 flex items-center justify-between gap-3 text-[12px]"><span className="text-mut">Condition</span><span className={cn('font-semibold', meta.color)}>{meta.label}</span></div>
                        <button onClick={() => setSelectedId(s.sensor_id)} className="mt-2.5 w-full rounded-lg bg-brand px-2.5 py-1.5 text-[11px] font-semibold text-[#100d1c]">Open sensor detail</button>
                      </div>
                    </Popup>
                  </CircleMarker>
                )
              })}
            </MapContainer>
            <div className="pointer-events-none absolute right-3 top-3 z-[500] hidden items-center gap-1.5 rounded-lg border border-line/80 bg-[#0B0A12]/85 px-2.5 py-1.5 text-[10px] text-sec backdrop-blur sm:flex">
              <Compass className="h-3 w-3 text-brand" /> Marker colour = latest congestion band
            </div>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line/70 px-4 py-2.5 text-[10.5px] text-mut">
            <span>Period: {formatDateTime(summary.period_start)} → {formatDateTime(summary.period_end)}</span>
            <span>Step: {summary.step_minutes} min · {sensors.filter((s) => s.is_sample).length} synthetic sensors</span>
          </div>
        </Card>

        <Card className="flex flex-col overflow-hidden">
          <CardHeader title="Sensors" subtitle={`${sensors.length} simulated detectors · sorted by speed (lowest first)`} icon={<Signal className="h-4 w-4" />} />
          <div className="scrollbar-thin max-h-[430px] flex-1 space-y-1.5 overflow-y-auto px-3 pb-3">
            {[...sensors].sort((a, b) => (a.latest?.speed_kmh ?? 999) - (b.latest?.speed_kmh ?? 999)).map((s) => {
              const meta = bandMeta(s.latest?.congestion)
              const active = s.sensor_id === selectedId
              return (
                <button key={s.sensor_id} onClick={() => setSelectedId(s.sensor_id)} className={cn('flex w-full items-center gap-3 rounded-xl border px-3 py-2.5 text-left transition', active ? 'border-brand/40 bg-brand/[0.08]' : 'border-line/65 bg-bg/25 hover:border-[#443c5b] hover:bg-elevated/60')}>
                  <span className="relative flex h-2.5 w-2.5 shrink-0 items-center justify-center"><span className="absolute h-2.5 w-2.5 rounded-full opacity-30" style={{ background: meta.hex }} /><span className="h-1.5 w-1.5 rounded-full" style={{ background: meta.hex }} /></span>
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-1.5"><span className="truncate text-xs font-semibold text-ink">{s.road_name}</span>{active && <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-brand" />}</span>
                    <span className="mt-0.5 block truncate text-[10.5px] text-mut">{s.sensor_id} · {s.region} · {s.latest ? formatDateTime(s.latest.timestamp) : 'No reading'}</span>
                  </span>
                  <span className="shrink-0 text-right">
                    <span className={cn('block text-[13px] font-semibold tabular', meta.color)}>{s.latest ? `${formatNumber(s.latest.speed_kmh, 1)}` : '—'}<span className="ml-0.5 text-[9.5px] font-normal text-mut">km/h</span></span>
                    <span className="mt-0.5 block text-[10px] text-mut tabular">{s.latest ? `${formatNumber(s.latest.volume_vph, 0)} veh/h` : ''}</span>
                  </span>
                </button>
              )
            })}
          </div>
        </Card>
      </div>

      {/* Selected sensor history + health */}
      {selected && (
        <div className="grid gap-5 xl:grid-cols-[minmax(0,1.65fr)_minmax(300px,1fr)]">
          <Card className="overflow-hidden">
            <CardHeader
              title={<span className="flex flex-wrap items-center gap-2"><MapPin className="h-4 w-4 text-brand" /> {selected.road_name}<span className={cn('rounded-full border px-2 py-0.5 text-[10px] font-medium', latestBand.chip === 'ok' ? 'border-ok/30 bg-ok/10 text-ok' : latestBand.chip === 'warn' ? 'border-warn/30 bg-warn/10 text-warn' : 'border-bad/30 bg-bad/10 text-bad')}>{latestBand.label}</span></span>}
              subtitle={`${selected.sensor_id} · ${selected.region} · latest recorded observation ${selected.latest ? formatDateTime(selected.latest.timestamp) : 'unavailable'}`}
              action={<Segmented size="sm" value={historyMetric} onChange={setHistoryMetric} options={[{ value: 'speed', label: 'Speed' }, { value: 'volume', label: 'Volume' }]} />}
            />
            <div className="flex flex-wrap items-center justify-between gap-2 px-5">
              <div className="flex flex-wrap gap-1.5">
                {[{ h: 6, l: '6 h' }, { h: 24, l: '24 h' }, { h: 72, l: '3 days' }, { h: 168, l: '7 days' }].map((o) => (
                  <button key={o.h} onClick={() => setHours(o.h)} className={cn('rounded-lg border px-2.5 py-1 text-[10.5px] font-medium transition', hours === o.h ? 'border-brand/35 bg-brand/10 text-[#d7caff]' : 'border-line/70 bg-bg/25 text-sec hover:text-ink')}>{o.l}</button>
                ))}
              </div>
              <span className="text-[10.5px] text-mut">{interval === '1h' ? 'Hourly averages' : '15-minute slots'}</span>
            </div>
            <div className="px-2 pb-3 pt-2 sm:px-3">
              {historyQuery.isLoading ? <div className="flex h-[280px] items-center justify-center text-xs text-mut">Loading sensor history…</div> : historyQuery.isError ? <ErrorBlock message={getErrorMessage(historyQuery.error)} onRetry={() => historyQuery.refetch()} className="m-2" /> : !historyChart ? <div className="flex h-[220px] items-center justify-center text-xs text-mut">No observations in this window.</div> : (
                <>
                  <ChartViewer chart={historyChart as any} height={280} />
                  {history?.quality_note && <p className="mt-1 flex items-center gap-1.5 px-2 text-[10.5px] text-mut"><Info className="h-3 w-3 shrink-0" /> {history.quality_note} Suspect readings are not repaired or hidden.</p>}
                </>
              )}
            </div>
            {history?.summary && history.items.length > 0 && (
              <div className="grid grid-cols-2 gap-px border-t border-line bg-line sm:grid-cols-4">
                <MiniStat label="Shown / observations" value={`${formatNumber(history.summary.shown, 0)} / ${formatNumber(history.summary.observations, 0)}`} />
                <MiniStat label="Speed range" value={`${formatNumber(history.summary.min_speed_kmh, 1)}–${formatNumber(history.summary.max_speed_kmh, 1)} km/h`} />
                <MiniStat label="Coverage" value={formatPct(history.summary.coverage_pct, 1)} />
                <MiniStat label="Suspect readings" value={formatPct(history.summary.suspect_pct, 1)} tone={history.summary.suspect_pct > 5 ? 'warn' : undefined} />
              </div>
            )}
          </Card>

          <Card>
            <CardHeader title="Sensor health & data quality" subtitle="Deterministic checks on this sensor's simulated history" icon={<ShieldAlert className="h-4 w-4" />} />
            <div className="space-y-4 px-5 pb-5">
              <div className="flex items-center gap-4 rounded-xl border border-line bg-bg/30 p-3.5">
                <ScoreRing value={selected.coverage_pct} size={62} stroke={5} tone={selected.coverage_pct >= 95 ? 'ok' : selected.coverage_pct >= 85 ? 'warn' : 'bad'} />
                <div><div className="text-xs font-semibold text-ink">Observation coverage</div><div className="mt-0.5 text-[11px] leading-relaxed text-mut">{formatNumber(selected.observation_count, 0)} observations vs expected 15-minute slots.</div></div>
              </div>
              <div className="space-y-1">
                <KeyValue label="Data quality"><Badge tone={selected.data_quality === 'good' ? 'ok' : selected.data_quality === 'fair' ? 'warn' : 'neutral'} dot className="capitalize">{humanize(selected.data_quality)}</Badge></KeyValue>
                <KeyValue label="Latest reading">{selected.latest ? `${formatNumber(selected.latest.speed_kmh, 1)} km/h · ${formatNumber(selected.latest.volume_vph, 0)} veh/h` : '—'}</KeyValue>
                <KeyValue label="Latest flag"><Badge tone={selected.latest?.quality_flag === 'ok' ? 'ok' : 'warn'}>{selected.latest?.quality_flag ?? '—'}</Badge></KeyValue>
                <KeyValue label="Mean speed (all history)">{selected.average_speed_kmh != null ? `${formatNumber(selected.average_speed_kmh, 1)} km/h` : '—'}</KeyValue>
                <KeyValue label="Mean volume (all history)">{selected.average_volume_vph != null ? `${formatNumber(selected.average_volume_vph, 0)} veh/h` : '—'}</KeyValue>
                <KeyValue label="Suspect readings">{formatPct(selected.suspect_pct, 1)}</KeyValue>
                <KeyValue label="First observation">{formatDateTime(selected.first_observation)}</KeyValue>
                <KeyValue label="Last observation">{formatDateTime(selected.last_observation)}</KeyValue>
                <KeyValue label="Forecast support"><Badge tone={selected.forecast_available ? 'ok' : 'neutral'}>{selected.forecast_available ? 'Supported' : 'Unavailable'}</Badge></KeyValue>
              </div>
              <div className="rounded-lg border border-line/70 bg-bg/30 px-3 py-2.5 text-[10.5px] leading-relaxed text-mut"><span className="font-medium text-sec">Quality rules.</span> Coverage compares stored rows with expected 15-minute slots. Suspect readings are counted separately and never replaced with estimates.</div>
            </div>
          </Card>
        </div>
      )}

      {/* Forecast */}
      {selected && (
        <Card className="overflow-hidden">
          <div className="flex flex-col gap-3 border-b border-line px-5 py-4 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex items-start gap-2.5">
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-brandm/60 text-[#cdbdff]"><Zap className="h-4 w-4" /></span>
              <div>
                <h3 className="text-[15px] font-semibold tracking-[-0.01em] text-ink">Short-horizon forecast · {selected.road_name}</h3>
                <p className="mt-0.5 text-xs leading-relaxed text-sec">Statistical forecast from past simulated observations only. Not a live traffic feed and not navigation advice.</p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Segmented value={String(horizon) as '15' | '30' | '60'} onChange={(v) => setHorizon(Number(v) as 15 | 30 | 60)} options={HORIZON_OPTIONS.map((o) => ({ value: String(o.value) as '15' | '30' | '60', label: o.label }))} />
              <Button variant="secondary" size="sm" loading={forecastQuery.isFetching} onClick={() => queryClient.invalidateQueries({ queryKey: ['traffic', 'forecast', selectedId, horizon] })}><RefreshCw className="h-3.5 w-3.5" /> Refresh</Button>
            </div>
          </div>

          {forecastQuery.isLoading ? <div className="p-5"><LoadingBlock label="Fitting the forecast model and measuring held-out error…" /></div> : forecastQuery.isError ? <div className="p-5"><ErrorBlock title="Forecast failed" message={getErrorMessage(forecastQuery.error)} onRetry={() => forecastQuery.refetch()} /></div> : !forecast ? <div className="p-5"><ErrorBlock title="Forecast unavailable" message="The backend returned no forecast for this sensor." onRetry={() => forecastQuery.refetch()} /></div> : (
            <div className="grid gap-0 xl:grid-cols-[350px_minmax(0,1fr)]">
              {/* Forecast summary */}
              <div className="space-y-4 border-line p-5 xl:border-r">
                <div>
                  <div className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.1em] text-mut"><Timer className="h-3.5 w-3.5 text-brand" /> Predicted speed in {forecast.horizon_minutes} minutes</div>
                  <div className="mt-1.5 flex flex-wrap items-baseline gap-2">
                    <span className="text-[34px] font-semibold leading-none tracking-[-0.03em] text-ink tabular">{formatNumber(forecast.predicted_speed_kmh, 1)}</span>
                    <span className="text-sm text-sec">km/h</span>
                    <span className={cn('ml-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold', bandFromLabel(forecast.predicted_speed_band) === 'free_flow' ? 'border-ok/30 bg-ok/10 text-ok' : bandFromLabel(forecast.predicted_speed_band) === 'moderate' ? 'border-warn/30 bg-warn/10 text-warn' : 'border-bad/30 bg-bad/10 text-bad')}>{forecast.predicted_speed_band}</span>
                  </div>
                  <div className="mt-1.5 text-[11px] text-mut">95% prediction interval <span className="font-medium text-sec tabular">{formatNumber(forecast.prediction_interval.lower, 1)} – {formatNumber(forecast.prediction_interval.upper, 1)} km/h</span></div>
                  <div className="mt-1 text-[11px] text-mut">Naive baseline at same horizon: <span className="font-medium text-sec tabular">{formatNumber(forecast.baseline_speed_kmh, 1)} km/h</span></div>
                </div>

                <div className="grid grid-cols-2 gap-2.5">
                  <ForecastMetric label="Holdout MAE" value={`${formatNumber(forecast.metrics.mae, 2)} km/h`} caption={`Baseline ${formatNumber(forecast.metrics.baseline_mae, 2)}`} />
                  <ForecastMetric label="Holdout RMSE" value={`${formatNumber(forecast.metrics.rmse, 2)} km/h`} caption={`Baseline ${formatNumber(forecast.metrics.baseline_rmse, 2)}`} />
                  <ForecastMetric label="Holdout MAPE" value={forecast.metrics.mape_pct != null ? `${formatNumber(forecast.metrics.mape_pct, 1)}%` : '—'} caption={forecast.metrics.baseline_mape_pct != null ? `Baseline ${formatNumber(forecast.metrics.baseline_mape_pct, 1)}%` : ''} />
                  <ForecastMetric label="MAE improvement" value={`${forecast.metrics.mae_improvement_pct >= 0 ? '+' : ''}${formatNumber(forecast.metrics.mae_improvement_pct, 1)}%`} caption="Versus naive baseline" tone={forecast.metrics.mae_improvement_pct > 0 ? 'ok' : 'warn'} icon={forecast.metrics.mae_improvement_pct >= 0 ? <TrendingUp className="h-3.5 w-3.5" /> : <TrendingDown className="h-3.5 w-3.5" />} />
                </div>

                <div className="rounded-xl border border-line bg-bg/30 p-3.5">
                  <div className="text-[10px] font-semibold uppercase tracking-[0.09em] text-mut">How this forecast was measured</div>
                  <div className="mt-2 space-y-1">
                    <KeyValue label="Model">{humanize(forecast.model)}</KeyValue>
                    <KeyValue label="Baseline">{humanize(forecast.baseline)}</KeyValue>
                    <KeyValue label="Training period">{formatDateTime(forecast.training_period.start)} → {formatDateTime(forecast.training_period.end)}</KeyValue>
                    <KeyValue label="Chronological holdout">{formatDateTime(forecast.test_period.start)} → {formatDateTime(forecast.test_period.end)} · {forecast.test_period.slots} slots</KeyValue>
                    <KeyValue label="Generated in">{formatNumber(forecast.generation_time_ms, 0)} ms</KeyValue>
                  </div>
                  <p className="mt-2 text-[10.5px] leading-relaxed text-mut">Errors are measured on a held-out period that comes after training. The final forecast is fitted on the earlier history only; future points are never treated as observations.</p>
                </div>

                {forecast.data_quality && Object.keys(forecast.data_quality).length > 0 && (
                  <div className="rounded-xl border border-warn/20 bg-warn/[0.04] p-3.5">
                    <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.09em] text-warn"><AlertTriangle className="h-3.5 w-3.5" /> Data quality notes</div>
                    <div className="mt-2 space-y-1">
                      {Object.entries(forecast.data_quality).filter(([, v]) => !Array.isArray(v) && (typeof v === 'number' || typeof v === 'string' || typeof v === 'boolean')).slice(0, 6).map(([k, v]) => (
                        <KeyValue key={k} label={humanize(k)}>{typeof v === 'number' ? formatNumber(v, 2) : String(v)}</KeyValue>
                      ))}
                    </div>
                    {Array.isArray((forecast.data_quality as any).warnings) && (forecast.data_quality as any).warnings.length > 0 && <ul className="mt-2 list-disc space-y-1 pl-4 text-[11px] leading-relaxed text-warn/90">{(forecast.data_quality as any).warnings.map((w: string, i: number) => <li key={i}>{w}</li>)}</ul>}
                  </div>
                )}

                {forecast.leakage_checks?.length > 0 && (
                  <details className="group rounded-xl border border-ok/20 bg-ok/[0.035] px-3.5 py-2.5">
                    <summary className="flex cursor-pointer list-none items-center justify-between text-[11px] font-semibold text-ok/90"><span className="inline-flex items-center gap-1.5"><ShieldCheckIcon /> Leakage checks passed ({forecast.leakage_checks.length})</span><span className="text-mut transition group-open:rotate-180">⌄</span></summary>
                    <ul className="mt-2 list-disc space-y-1 pl-4 text-[10.5px] leading-relaxed text-sec">{forecast.leakage_checks.map((l, i) => <li key={i}>{l}</li>)}</ul>
                  </details>
                )}
              </div>

              {/* Forecast chart */}
              <div className="min-w-0 p-3 sm:p-4">
                <div className="mb-1 flex flex-wrap items-center justify-between gap-2 px-2">
                  <div><h4 className="text-sm font-semibold text-ink">Actual vs predicted speed</h4><div className="mt-0.5 text-[11px] text-mut">Recorded history · holdout comparison · {forecast.horizon_minutes}-minute forecast with 95% band</div></div>
                  <div className="flex items-center gap-3 text-[10px] text-mut"><span className="inline-flex items-center gap-1.5"><span className="h-0.5 w-4 bg-[#D7D2E8]" /> Recorded</span><span className="inline-flex items-center gap-1.5"><span className="h-0.5 w-4 bg-brand" /> Forecast</span><span className="inline-flex items-center gap-1.5"><span className="h-0.5 w-4 border-t border-dashed border-[#8e899f]" /> Baseline</span></div>
                </div>
                {forecastChart ? <ChartViewer chart={forecastChart as any} height={390} /> : <div className="flex h-[300px] items-center justify-center text-xs text-mut">No chart data.</div>}
                <div className="mx-2 mt-1 flex items-start gap-2 rounded-lg border border-line/70 bg-bg/30 px-3 py-2.5 text-[10.5px] leading-relaxed text-mut"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-info" /> {forecast.chart.note || 'Shaded area is the 95% prediction interval. Points after the dashed forecast-start line are model predictions, not measurements.'}</div>
              </div>
            </div>
          )}
        </Card>
      )}
    </div>
  )
}

/* --------------------------------- Sub-components --------------------------------- */

function MapFocus({ sensor }: { sensor: TrafficSensor | null }) {
  const map = useMap()
  useEffect(() => {
    if (!sensor) return
    map.flyTo([sensor.latitude, sensor.longitude], Math.max(map.getZoom(), 12), { duration: 0.7 })
  }, [sensor?.sensor_id]) // eslint-disable-line react-hooks/exhaustive-deps
  return null
}

function TrafficStat({ icon, label, value, caption, tone }: { icon: React.ReactNode; label: string; value: string; caption?: string; tone?: 'warn' }) {
  return (
    <div className="rounded-xl border border-line bg-surface px-4 py-3.5">
      <div className="flex items-center justify-between"><span className="text-[10.5px] font-semibold uppercase tracking-[0.1em] text-mut">{label}</span><span className={cn('text-mut', tone === 'warn' && 'text-warn')}>{icon}</span></div>
      <div className="mt-1.5 truncate text-[21px] font-semibold leading-tight tracking-[-0.02em] text-ink tabular">{value}</div>
      {caption && <div className="mt-0.5 truncate text-[11px] text-mut">{caption}</div>}
    </div>
  )
}

function MiniStat({ label, value, tone }: { label: string; value: string; tone?: 'warn' }) {
  return (
    <div className="bg-surface px-4 py-3">
      <div className="text-[9.5px] font-semibold uppercase tracking-[0.08em] text-mut">{label}</div>
      <div className={cn('mt-1 truncate text-[13px] font-semibold tabular text-ink', tone === 'warn' && 'text-warn')}>{value}</div>
    </div>
  )
}

function ForecastMetric({ label, value, caption, tone, icon }: { label: string; value: string; caption?: string; tone?: 'ok' | 'warn'; icon?: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-line bg-bg/30 px-3.5 py-3">
      <div className="flex items-center justify-between gap-1"><span className="text-[9.5px] font-semibold uppercase tracking-[0.08em] text-mut">{label}</span><span className={cn('text-mut', tone === 'ok' && 'text-ok', tone === 'warn' && 'text-warn')}>{icon}</span></div>
      <div className={cn('mt-1 text-[15px] font-semibold tabular text-ink', tone === 'ok' && 'text-ok', tone === 'warn' && 'text-warn')}>{value}</div>
      {caption && <div className="mt-0.5 truncate text-[10px] text-mut">{caption}</div>}
    </div>
  )
}

function ShieldCheckIcon() {
  return <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" className="h-3.5 w-3.5" aria-hidden><path d="M10 2.5l6 2.2v4.7c0 3.8-2.5 6.6-6 8-3.5-1.4-6-4.2-6-8V4.7l6-2.2z" strokeLinejoin="round" /><path d="M7.2 9.9l1.9 1.9 3.7-3.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
}

function TrafficSkeleton() {
  return (
    <div className="space-y-5">
      <Skeleton className="h-14 w-full" />
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[94px]" />)}</div>
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.7fr)_minmax(320px,1fr)]">
        <Skeleton className="h-[500px] w-full" />
        <Skeleton className="h-[500px] w-full" />
      </div>
    </div>
  )
}
