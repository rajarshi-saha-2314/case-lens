import { useState, type FormEvent } from 'react'
import { api, errorMessage } from '../api/client'
import type { CaseDetail } from '../api/types'
import { actionLabel, ErrorNote } from '../components/ui'

const ACTIONS = [
  { value: 'ESCALATE', label: 'Escalate', help: 'Send to a senior investigator / MLRO' },
  { value: 'DISMISS', label: 'Dismiss', help: 'Activity explained; close as false positive' },
  { value: 'FILE_STR', label: 'File STR', help: 'Report to FIU-IND as suspicious' },
]

/** The human decision. Recorded separately from the AI recommendation, with a mandatory reason. */
export default function DecisionForm({ c, onDone }: { c: CaseDetail; onDone: () => void }) {
  const [action, setAction] = useState('')
  const [reason, setReason] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await api.post(`/cases/${c.id}/decision`, { action, reason })
      onDone()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-3">
      <p className="text-xs text-slate-500">
        AI recommended <strong>{actionLabel(c.ai_recommendation)}</strong>. That is only a suggestion; your decision is recorded
        separately, with your reason, in the audit log.
      </p>
      <fieldset className="space-y-2">
        <legend className="sr-only">Decision</legend>
        {ACTIONS.map((a) => (
          <label key={a.value} className={`flex cursor-pointer items-start gap-2 rounded-md p-2 ring-1 ${action === a.value ? 'bg-slate-50 ring-slate-900' : 'ring-slate-200'}`}>
            <input type="radio" name="action" value={a.value} checked={action === a.value} onChange={() => setAction(a.value)} className="mt-1" />
            <span>
              <span className="text-sm font-medium">{a.label}</span>
              <span className="block text-xs text-slate-500">{a.help}</span>
            </span>
          </label>
        ))}
      </fieldset>
      <label className="block text-sm">
        <span className="font-medium">Reason (required)</span>
        <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={4} required minLength={10}
          className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          placeholder="What did you verify, and why is this the right outcome?" />
      </label>
      {error && <ErrorNote message={error} />}
      <button disabled={busy || !action || reason.trim().length < 10}
        className="w-full rounded-md bg-slate-900 px-3 py-2 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-50">
        {busy ? 'Recording…' : 'Record decision'}
      </button>
    </form>
  )
}
