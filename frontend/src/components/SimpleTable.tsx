import type { ReactNode } from 'react'
import { cn, formatNumber } from '../lib/format'

export default function SimpleTable({
  columns, rows, maxHeight = 360, dense = false, className, rowKey, onRowClick, emptyMessage = 'No rows to display.',
}: {
  columns: { key: string; label?: string; align?: 'left' | 'right' | 'center'; render?: (row: Record<string, any>) => ReactNode; className?: string }[]
  rows: Record<string, any>[]
  maxHeight?: number | string
  dense?: boolean
  className?: string
  rowKey?: (row: Record<string, any>, index: number) => string | number
  onRowClick?: (row: Record<string, any>, index: number) => void
  emptyMessage?: string
}) {
  return (
    <div className={cn('scrollbar-thin overflow-auto rounded-lg border border-line/80', className)} style={{ maxHeight }}>
      <table className="w-full min-w-max border-collapse text-left text-xs">
        <thead className="sticky top-0 z-10 bg-elevated/95 backdrop-blur">
          <tr>
            {columns.map((col) => (
              <th
                key={col.key}
                scope="col"
                className={cn('whitespace-nowrap border-b border-line px-3 font-semibold uppercase tracking-[0.06em] text-mut', dense ? 'py-1.5 text-[10px]' : 'py-2.5 text-[10px]', col.align === 'right' ? 'text-right' : col.align === 'center' ? 'text-center' : 'text-left', col.className)}
              >
                {col.label ?? col.key.replace(/_/g, ' ')}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 ? (
            <tr>
              <td colSpan={columns.length} className="px-3 py-8 text-center text-xs text-mut">
                {emptyMessage}
              </td>
            </tr>
          ) : (
            rows.map((row, idx) => (
              <tr
                key={rowKey ? rowKey(row, idx) : idx}
                onClick={onRowClick ? () => onRowClick(row, idx) : undefined}
                className={cn('border-b border-line/50 last:border-0', onRowClick && 'cursor-pointer transition-colors hover:bg-elevated/60', idx % 2 === 1 && 'bg-[#13111d]/40')}
              >
                {columns.map((col) => {
                  const value = row[col.key]
                  return (
                    <td key={col.key} className={cn('whitespace-nowrap px-3 text-sec', dense ? 'py-1.5' : 'py-2.5', col.align === 'right' ? 'text-right tabular' : col.align === 'center' ? 'text-center' : 'text-left', col.className)}>
                      {col.render ? col.render(row) : value === null || value === undefined || value === '' ? <span className="text-mut/60">—</span> : typeof value === 'number' ? formatNumber(value, 4) : typeof value === 'boolean' ? (value ? 'Yes' : 'No') : typeof value === 'object' ? <code className="text-[11px] text-mut">{JSON.stringify(value)}</code> : String(value)}
                    </td>
                  )
                })}
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
  )
}
