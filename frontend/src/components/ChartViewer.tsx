import { useMemo } from 'react'
import Plotly from 'plotly.js-dist-min'
import createPlotlyComponent from 'react-plotly.js/factory'
import type { ChartSpec } from '../lib/types'

const Plot = createPlotlyComponent(Plotly)

const AXIS = {
  gridcolor: 'rgba(152,117,245,0.10)',
  zerolinecolor: 'rgba(152,117,245,0.16)',
  linecolor: 'rgba(152,117,245,0.18)',
  tickfont: { color: '#8e899f', size: 10 },
  titlefont: { color: '#A5A0B4', size: 11 },
  automargin: true,
}

const BASE_LAYOUT: Record<string, any> = {
  paper_bgcolor: 'rgba(0,0,0,0)',
  plot_bgcolor: 'rgba(0,0,0,0)',
  font: { family: 'Inter, ui-sans-serif, system-ui', color: '#A5A0B4', size: 11 },
  margin: { l: 52, r: 18, t: 12, b: 46 },
  hoverlabel: { bgcolor: '#201D2C', bordercolor: '#443c5b', font: { color: '#F5F3FA', family: 'Inter, sans-serif', size: 11 } },
  showlegend: false,
  legend: { orientation: 'h', x: 0, y: 1.12, font: { color: '#A5A0B4', size: 10 }, bgcolor: 'rgba(0,0,0,0)' },
  xaxis: AXIS,
  yaxis: AXIS,
  autosize: true,
}

const CONFIG = { responsive: true, displaylogo: false, modeBarButtonsToRemove: ['lasso2d', 'select2d', 'autoScale2d'], scrollZoom: false }

function buildTraces(chart: ChartSpec): { data: any[]; layout: Record<string, any> } {
  const d = chart.data || {}
  const layout: Record<string, any> = { ...BASE_LAYOUT, xaxis: { ...AXIS, title: { text: chart.x_label, font: { color: '#8e899f', size: 11 }, standoff: 8 } }, yaxis: { ...AXIS, title: { text: chart.y_label, font: { color: '#8e899f', size: 11 }, standoff: 8 } } }

  if (chart.type === 'bar') {
    const labels: string[] = (d.labels ?? []).map(String)
    const values = d.values ?? []
    return {
      data: [
        {
          type: 'bar',
          x: labels,
          y: values,
          marker: {
            color: values,
            colorscale: [
              [0, 'rgba(101,168,245,0.55)'],
              [0.5, '#9875F5'],
              [1, '#C9B6FF'],
            ],
            line: { width: 0 },
            cornerradius: 5,
          },
          hovertemplate: '%{x}<br><b>%{y:,.3~s}</b><extra></extra>',
        },
      ],
      layout: { ...layout, bargap: 0.34, xaxis: { ...layout.xaxis, type: 'category', tickangle: labels.some((l) => l.length > 12) ? -24 : 0, tickfont: { size: 10, color: '#8e899f' } } },
    }
  }

  if (chart.type === 'histogram') {
    const bins: number[] = d.bins ?? []
    const counts: number[] = d.counts ?? []
    let centers: number[] = []
    let width: number | null = null
    if (bins.length === counts.length + 1) {
      centers = counts.map((_, i) => (bins[i] + bins[i + 1]) / 2)
      width = bins.length > 1 ? (bins[1] - bins[0]) * 0.92 : null
    } else if (bins.length === counts.length) {
      centers = bins
    }
    return {
      data: [
        {
          type: 'bar',
          x: centers,
          y: counts,
          width,
          marker: { color: 'rgba(152,117,245,0.72)', line: { color: '#b49cff', width: 0.6 } },
          hovertemplate: '%{x}<br>Frequency: %{y}<extra></extra>',
        },
      ],
      layout: { ...layout, bargap: 0.06 },
    }
  }

  if (chart.type === 'scatter' || chart.type === 'scatter_groups') {
    const data: any[] = []
    if (chart.type === 'scatter_groups') {
      const groups = d.groups ?? []
      const palette = ['#9875F5', '#65A8F5', '#35C981', '#EAB34C', '#EF6675', '#F08A5D', '#C084FC', '#2DD4BF']
      groups.forEach((g: any, i: number) => {
        data.push({ type: 'scatter', mode: 'markers', name: g.name, x: g.x, y: g.y, marker: { size: 6, color: palette[i % palette.length], opacity: 0.78, line: { width: 0 } }, hovertemplate: `${g.name}<br>%{x}, %{y}<extra></extra>` })
      })
      layout.showlegend = groups.length <= 8
      layout.margin = { l: 52, r: 18, t: 30, b: 46 }
    } else {
      data.push({ type: 'scatter', mode: 'markers', name: 'Observations', x: d.x, y: d.y, marker: { size: 5.5, color: 'rgba(152,117,245,0.68)', line: { width: 0 } }, hovertemplate: '%{x}, %{y}<extra></extra>' })
      if (d.line) {
        data.push({ type: 'scatter', mode: 'lines', name: d.line.name ?? 'Fit', x: d.line.x, y: d.line.y, line: { color: '#EAB34C', width: 2.2 }, hoverinfo: 'skip' })
      }
    }
    return { data, layout }
  }

  if (chart.type === 'line') {
    const series: any[] = d.series ?? []
    const data: any[] = []
    series.forEach((s: any) => {
      const name = String(s.name ?? '')
      const isLower = /lower/i.test(name)
      const isUpper = /upper/i.test(name)
      const isBaseline = /baseline/i.test(name)
      const isForecast = /forecast/i.test(name)
      const isActual = /actual|history/i.test(name)
      if (isLower) {
        data.push({ type: 'scatter', mode: 'lines', x: s.x, y: s.y, name, line: { color: 'rgba(152,117,245,0.0)', width: 0 }, hoverinfo: 'skip', showlegend: false })
      } else if (isUpper) {
        data.push({ type: 'scatter', mode: 'lines', x: s.x, y: s.y, name, fill: 'tonexty', fillcolor: 'rgba(152,117,245,0.12)', line: { color: 'rgba(152,117,245,0.0)', width: 0 }, hoverinfo: 'skip', showlegend: false })
      } else if (isBaseline) {
        data.push({ type: 'scatter', mode: 'lines', x: s.x, y: s.y, name, line: { color: '#8e899f', width: 1.6, dash: 'dot' }, hovertemplate: `${name}<br>%{x}<br>%{y:.2f}<extra></extra>` })
      } else if (isForecast) {
        data.push({ type: 'scatter', mode: 'lines+markers', x: s.x, y: s.y, name, line: { color: '#9875F5', width: 2.4, dash: 'dash' }, marker: { size: 5, color: '#9875F5' }, hovertemplate: `${name}<br>%{x}<br>%{y:.2f}<extra></extra>` })
      } else {
        data.push({ type: 'scatter', mode: 'lines', x: s.x, y: s.y, name, line: { color: isActual ? '#D7D2E8' : '#65A8F5', width: 2 }, hovertemplate: `${name}<br>%{x}<br>%{y:.2f}<extra></extra>` })
      }
    })
    if (d.forecast_start) {
      layout.shapes = [{ type: 'line', x0: d.forecast_start, x1: d.forecast_start, yref: 'paper', y0: 0, y1: 1, line: { color: 'rgba(234,179,76,0.6)', width: 1, dash: 'dash' } }]
      layout.annotations = [{ x: d.forecast_start, yref: 'paper', y: 1.02, text: 'Forecast start', showarrow: false, font: { color: '#EAB34C', size: 10 }, xanchor: 'left' }]
    }
    layout.showlegend = true
    layout.margin = { l: 52, r: 18, t: 34, b: 46 }
    return { data, layout }
  }

  if (chart.type === 'heatmap') {
    return {
      data: [
        {
          type: 'heatmap',
          z: d.z,
          x: d.x,
          y: d.y,
          zmin: -1,
          zmax: 1,
          colorscale: [
            [0, '#3b6fd4'],
            [0.25, '#2e4d8f'],
            [0.5, '#171522'],
            [0.75, '#9c4b3f'],
            [1, '#f08a5d'],
          ],
          colorbar: { thickness: 9, len: 0.75, outlinewidth: 0, tickfont: { color: '#8e899f', size: 10 }, title: { text: 'r', font: { color: '#8e899f', size: 10 } } },
          hovertemplate: '%{y} × %{x}<br>r = %{z:.3f}<extra></extra>',
        },
      ],
      layout: { ...layout, margin: { l: 74, r: 16, t: 12, b: 64 }, xaxis: { ...layout.xaxis, tickangle: -24, tickfont: { size: 9, color: '#8e899f' } }, yaxis: { ...layout.yaxis, tickfont: { size: 9, color: '#8e899f' } } },
    }
  }

  return { data: [], layout }
}

export default function ChartViewer({ chart, height = 310, compact = false }: { chart: ChartSpec; height?: number; compact?: boolean }) {
  const { data, layout } = useMemo(() => buildTraces(chart), [chart])
  return (
    <div className="w-full" role="img" aria-label={chart.description || chart.title}>
      <Plot
        data={data}
        layout={{ ...layout, height, width: undefined }}
        config={CONFIG}
        style={{ width: '100%', height }}
        useResizeHandler
      />
      {!compact && chart.description && <p className="mt-1 px-1 text-[11px] leading-relaxed text-mut">{chart.description}</p>}
    </div>
  )
}
