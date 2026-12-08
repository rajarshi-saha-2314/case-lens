import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import type { AlertSummary } from '../api/types'
import { useAuth } from '../auth'
import { actionLabel, Card, ErrorNote, PriorityBadge, RiskBar, Spinner, StatusPill } from '../components/ui'

const RULES = ['STRUCTURING', 'RAPID_MOVEMENT', 'FAN_IN', 'WATCHLIST', 'LARGE_VALUE']

export default function AlertQueue() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const [items, setItems] = useState<AlertSummary[] | null>(null)
  const [priority, setPriority] = useState('')
  const [rule, setRule] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [running, setRunning] = useState<number | null>(null)

  useEffect(() => {
    const params: Record<string, string> = {}
    if (priority) params.priority = priority
    if (rule) params.rule = rule
    setItems(null)
    api.get<{ items: AlertSummary[] }>('/alerts', { params })
      .then((r) => setItems(r.data.items))
      .catch((e) => setError(errorMessage(e)))
  }, [priority, rule])

  const investigate = async (alertId: number) => {
    setRunning(alertId)
    setError(null)
    try {
      const r = await api.post<{ case_id: number }>(`/alerts/${alertId}/investigate`)
      navigate(`/cases/${r.data.case_id}`)
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setRunning(null)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Alert queue</h1>
          <p className="text-sm text-slate-600">Ranked by hybrid risk: rule severity + Isolation Forest anomaly score.</p>
        </div>
        <div className="flex gap-2 text-sm">
          <select className="rounded-md border border-slate-300 bg-white px-2 py-1.5" value={priority} onChange={(e) => setPriority(e.target.value)} aria-label="Priority">
            <option value="">All priorities</option>
            <option value="HIGH">High</option>
            <option value="MEDIUM">Medium</option>
            <option value="LOW">Low</option>
          </select>
          <select className="rounded-md border border-slate-300 bg-white px-2 py-1.5" value={rule} onChange={(e) => setRule(e.target.value)} aria-label="Rule">
            <option value="">All rules</option>
            {RULES.map((r) => <option key={r} value={r}>{r.replace('_', ' ')}</option>)}
          </select>
        </div>
      </div>
      {error && <ErrorNote message={error} />}
      <Card>
        {!items ? <Spinner label="Loading alerts…" /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="py-2 pr-3">#</th><th className="pr-3">Risk</th><th className="pr-3">Priority</th>
                  <th className="pr-3">Customer / account</th><th className="pr-3">Rule hits</th>
                  <th className="pr-3">Anomaly</th><th className="pr-3">Case</th><th />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((a, i) => (
                  <tr key={a.id} className="hover:bg-slate-50">
                    <td className="py-2 pr-3 text-slate-400 tabular-nums">{i + 1}</td>
                    <td className="pr-3"><RiskBar value={a.risk_score} /></td>
                    <td className="pr-3"><PriorityBadge priority={a.priority} /></td>
                    <td className="pr-3">
                      <div className="font-medium">{a.customer_name}</div>
                      <div className="text-xs text-slate-500">{a.account_number} · {a.customer_type}</div>
                    </td>
                    <td className="pr-3">
                      <div className="flex flex-wrap gap-1">
                        {a.rules.length ? a.rules.map((r) => (
                          <span key={r} className="rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-700">{r}</span>
                        )) : <span className="text-xs text-slate-400">anomaly only</span>}
                      </div>
                    </td>
                    <td className="pr-3 tabular-nums">{a.anomaly_score.toFixed(2)}</td>
                    <td className="pr-3">
                      {a.case ? (
                        <div className="space-y-0.5">
                          <StatusPill status={a.case.status} />
                          <div className="text-xs text-slate-500">AI: {actionLabel(a.case.ai_recommendation)}</div>
                        </div>
                      ) : <span className="text-xs text-slate-400">No case yet</span>}
                    </td>
                    <td className="py-2 text-right">
                      {a.case ? (
                        <Link to={`/cases/${a.case.id}`} className="rounded-md bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800">Open case</Link>
                      ) : user?.role === 'analyst' ? (
                        <button onClick={() => investigate(a.id)} disabled={running !== null}
                          className="rounded-md px-3 py-1.5 text-xs font-semibold text-slate-700 ring-1 ring-slate-300 hover:bg-slate-100 disabled:opacity-50">
                          {running === a.id ? 'Investigating…' : 'Run AI investigation'}
                        </button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {items.length === 0 && <p className="py-6 text-center text-sm text-slate-500">No alerts match these filters.</p>}
          </div>
        )}
      </Card>
      {running !== null && <Spinner label="The agent is gathering evidence and drafting the case file. This can take a minute or two…" />}
    </div>
  )
}
