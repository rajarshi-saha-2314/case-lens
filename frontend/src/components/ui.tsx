import { useEffect, useState, type ReactNode } from 'react'
import { onWakeChange } from '../api/client'

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 text-sm text-slate-500" role="status">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-slate-300 border-t-slate-700" />
      {label ?? 'Loading…'}
    </div>
  )
}

export function WakeBanner() {
  const [waking, setWaking] = useState(false)
  useEffect(() => onWakeChange(setWaking), [])
  if (!waking) return null
  return (
    <div className="flex items-center justify-center gap-3 bg-amber-50 px-4 py-2 text-sm text-amber-900 ring-1 ring-amber-200">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-amber-300 border-t-amber-800" />
      Backend waking up… the free-tier server sleeps when idle, this can take up to a minute. Retrying automatically.
    </div>
  )
}

const PRIORITY: Record<string, string> = {
  HIGH: 'bg-red-50 text-red-800 ring-red-200',
  MEDIUM: 'bg-amber-50 text-amber-900 ring-amber-200',
  LOW: 'bg-slate-100 text-slate-700 ring-slate-200',
}
export function PriorityBadge({ priority }: { priority: string }) {
  const icon = priority === 'HIGH' ? '▲' : priority === 'MEDIUM' ? '◆' : '▽'
  return (
    <span className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-xs font-medium ring-1 ${PRIORITY[priority] ?? PRIORITY.LOW}`}>
      <span aria-hidden>{icon}</span>
      {priority}
    </span>
  )
}

const ACTION_LABEL: Record<string, string> = { ESCALATE: 'Escalate', DISMISS: 'Dismiss', FILE_STR: 'File STR' }
export const actionLabel = (a: string | null | undefined) => (a ? (ACTION_LABEL[a] ?? a) : '—')

export function StatusPill({ status }: { status: string }) {
  return <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">{status.replace('_', ' ')}</span>
}

export function Card({ title, children, actions }: { title?: string; children: ReactNode; actions?: ReactNode }) {
  return (
    <section className="rounded-lg bg-white p-4 shadow-sm ring-1 ring-slate-200">
      {(title || actions) && (
        <div className="mb-3 flex items-center justify-between gap-2">
          {title && <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">{title}</h2>}
          {actions}
        </div>
      )}
      {children}
    </section>
  )
}

export function RiskBar({ value }: { value: number }) {
  return (
    <div className="flex items-center gap-2" title={`Risk ${value.toFixed(1)} / 100`}>
      <div className="h-1.5 w-20 rounded-full bg-slate-200">
        <div className="h-1.5 rounded-full bg-slate-700" style={{ width: `${Math.min(100, value)}%` }} />
      </div>
      <span className="w-10 text-right text-sm font-semibold tabular-nums">{value.toFixed(1)}</span>
    </div>
  )
}

export function ErrorNote({ message }: { message: string }) {
  return <div className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-800 ring-1 ring-red-200">{message}</div>
}

export const fmtINR = (n: number) => `₹${n.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
