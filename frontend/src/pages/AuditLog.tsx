import { useEffect, useState } from 'react'
import { api, errorMessage } from '../api/client'
import type { AuditEntry } from '../api/types'
import { Card, ErrorNote, Spinner } from '../components/ui'

const ACTIONS = ['', 'ALERT_CREATED', 'AGENT_RUN', 'AGENT_RUN_FAILED', 'INVESTIGATION_REQUESTED', 'CASE_VIEWED',
  'CASE_STATUS_CHANGED', 'DECISION_RECORDED', 'DECISION_DENIED', 'LOGIN', 'LOGIN_FAILED', 'DATA_SEEDED',
  'POLICIES_INGESTED', 'PIPELINE_RUN']
const PAGE = 50

export default function AuditLog() {
  const [action, setAction] = useState('')
  const [offset, setOffset] = useState(0)
  const [data, setData] = useState<{ total: number; items: AuditEntry[] } | null>(null)
  const [open, setOpen] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setData(null)
    api.get('/audit', { params: { action: action || undefined, limit: PAGE, offset } })
      .then((r) => setData(r.data))
      .catch((e) => setError(errorMessage(e)))
  }, [action, offset])

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Audit log</h1>
          <p className="text-sm text-slate-600">Append-only: the database rejects updates and deletes. Read-only here.</p>
        </div>
        <select className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm" value={action} aria-label="Action"
          onChange={(e) => { setAction(e.target.value); setOffset(0) }}>
          {ACTIONS.map((a) => <option key={a} value={a}>{a || 'All actions'}</option>)}
        </select>
      </div>
      {error && <ErrorNote message={error} />}
      <Card>
        {!data ? <Spinner /> : (
          <>
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
                <tr><th className="py-2 pr-3">Time</th><th className="pr-3">Actor</th><th className="pr-3">Action</th><th className="pr-3">Entity</th><th>Details</th></tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((e) => (
                  <tr key={e.id} className="align-top">
                    <td className="whitespace-nowrap py-2 pr-3 text-slate-500 tabular-nums">{new Date(e.ts).toLocaleString('en-IN')}</td>
                    <td className="pr-3 py-2">{e.actor}</td>
                    <td className="pr-3 py-2 font-mono text-xs">{e.action}</td>
                    <td className="pr-3 py-2 text-slate-600">{e.entity_type}{e.entity_id ? ` #${e.entity_id}` : ''}</td>
                    <td className="py-2">
                      <button className="text-xs text-slate-600 underline-offset-2 hover:underline" onClick={() => setOpen(open === e.id ? null : e.id)}>
                        {open === e.id ? 'Hide' : 'Show'}
                      </button>
                      {open === e.id && (
                        <pre className="mt-1 max-w-xl overflow-x-auto rounded bg-slate-50 p-2 text-xs">{JSON.stringify(e.metadata, null, 2)}</pre>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="mt-3 flex items-center justify-between text-sm text-slate-600">
              <span>{data.total.toLocaleString()} entries</span>
              <div className="flex gap-2">
                <button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))} className="rounded px-2 py-1 ring-1 ring-slate-300 disabled:opacity-40">Newer</button>
                <button disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)} className="rounded px-2 py-1 ring-1 ring-slate-300 disabled:opacity-40">Older</button>
              </div>
            </div>
          </>
        )}
      </Card>
    </div>
  )
}
