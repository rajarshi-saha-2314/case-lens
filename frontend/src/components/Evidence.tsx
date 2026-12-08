import type { ReactNode } from 'react'
import type { Evidence } from '../api/types'
import { fmtINR } from './ui'

export function CitationChip({ id, verified, active, onClick }: {
  id: string; verified: boolean; active?: boolean; onClick: () => void
}) {
  const cls = verified
    ? 'bg-emerald-50 text-emerald-900 ring-emerald-300 hover:bg-emerald-100'
    : 'bg-red-50 text-red-900 ring-red-300 hover:bg-red-100'
  return (
    <button type="button" onClick={onClick}
      title={verified ? 'Verified: this id was returned by the agent\'s tools' : 'Unverified: not found in the evidence the tools returned'}
      className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-mono text-xs ring-1 ${cls} ${active ? 'outline-2 outline-offset-1 outline-slate-900' : ''}`}>
      <span aria-hidden>{verified ? '✓' : '✗'}</span>{id}
    </button>
  )
}

const Row = ({ k, v }: { k: string; v: ReactNode }) => (
  <div className="grid grid-cols-3 gap-2 py-1 text-sm">
    <dt className="text-slate-500">{k}</dt>
    <dd className="col-span-2 break-words">{v}</dd>
  </div>
)

export function EvidencePanel({ refId, evidence, onClose }: { refId: string; evidence?: Evidence; onClose: () => void }) {
  return (
    <div className="rounded-lg bg-white p-4 shadow-sm ring-1 ring-slate-300">
      <div className="mb-2 flex items-center justify-between">
        <h3 className="font-mono text-sm font-semibold">{refId}</h3>
        <button onClick={onClose} className="text-sm text-slate-500 hover:text-slate-900" aria-label="Close evidence">✕</button>
      </div>
      {!evidence ? (
        <p className="rounded bg-red-50 p-2 text-sm text-red-800">
          This id is not in the evidence the agent's tools returned. Treat the claim citing it as unsupported.
        </p>
      ) : evidence.type === 'transaction' ? <TxnEvidence c={evidence.content} />
        : evidence.type === 'policy' ? <PolicyEvidence c={evidence.content} />
          : <AccountEvidence c={evidence.content} />}
    </div>
  )
}

function TxnEvidence({ c }: { c: Record<string, unknown> }) {
  const memo = c.memo as string | null
  return (
    <dl className="divide-y divide-slate-100">
      <Row k="Date" v={new Date(String(c.ts)).toLocaleString('en-IN')} />
      <Row k="Amount" v={<span className="font-semibold">{fmtINR(Number(c.amount))}</span>} />
      <Row k="Direction" v={String(c.direction)} />
      <Row k="Channel" v={String(c.channel).toUpperCase()} />
      <Row k="Counterparty" v={String(c.counterparty_name ?? '—')} />
      <Row k="Cpty account" v={String(c.counterparty_account ?? '—')} />
      <Row k="Memo" v={memo ? <span className="italic">“{memo}” <span className="not-italic text-xs text-slate-500">(customer-supplied text)</span></span> : '—'} />
    </dl>
  )
}

function PolicyEvidence({ c }: { c: Record<string, unknown> }) {
  return (
    <div className="space-y-2 text-sm">
      <p className="font-medium">{String(c.title)}</p>
      <p className="leading-relaxed text-slate-700">{String(c.text)}</p>
      <p className="text-xs text-slate-500">Retrieved by semantic search (similarity {Number(c.similarity).toFixed(2)})</p>
    </div>
  )
}

function AccountEvidence({ c }: { c: Record<string, unknown> }) {
  const act = (c.activity ?? {}) as Record<string, unknown>
  return (
    <dl className="divide-y divide-slate-100">
      <Row k="Customer" v={String(c.customer_name)} />
      <Row k="Type / occupation" v={`${c.customer_type} · ${c.occupation}`} />
      <Row k="KYC risk" v={String(c.kyc_risk)} />
      <Row k="Account" v={`${c.account_number} (${c.account_type}, opened ${c.account_opened})`} />
      <Row k="Transactions" v={String(act.transactions)} />
      <Row k="Total in / out" v={`${fmtINR(Number(act.total_in_inr))} / ${fmtINR(Number(act.total_out_inr))}`} />
      <Row k="Cash volume" v={fmtINR(Number(act.cash_volume_inr))} />
      <Row k="Period" v={String(act.period ?? '—')} />
    </dl>
  )
}
