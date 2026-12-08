import { useEffect, useState } from 'react'
import { api, errorMessage } from '../api/client'
import { Card, ErrorNote, Spinner } from '../components/ui'

type Ranking = Record<string, number>
interface DetectionEval {
  generated_at: string
  headline: {
    seed: number; k: number; rules_only_precision: number; hybrid_precision: number
    relative_precision_improvement_pct: number; mean_over_seeds_relative_improvement_pct: number
    mean_over_seeds_rules_only_precision: number; mean_over_seeds_hybrid_precision: number
  }
  mean_over_seeds: Record<string, Ranking>
  per_seed: { seed: number; accounts: number; transactions: number; suspicious_accounts: number
    ranking: Record<string, Ranking>; alert_sets: Record<string, { alerts: number; true_positives: number; precision: number; recall: number }> }[]
}
interface CitationEval { cases: number; findings: number; verified_findings: number; verified_ratio: number; provider?: string; model?: string }
interface MetricsResponse {
  detection_eval: DetectionEval | null
  citation_eval: CitationEval | null
  live: { alerts_by_priority: Record<string, number>; cases_by_status: Record<string, number>; decisions: number; analyst_agreed_with_ai: number }
}

const METHODS: [string, string][] = [['rules_only', 'Rules only'], ['anomaly_only', 'Anomaly only'], ['hybrid', 'Hybrid']]
const SERIES_1 = '#257de0' // single-series bar colour (reference palette slot 1)

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="rounded-lg bg-white p-4 shadow-sm ring-1 ring-slate-200">
      <div className="text-sm text-slate-500">{label}</div>
      <div className="mt-1 text-2xl font-semibold">{value}</div>
      {note && <div className="mt-1 text-xs text-slate-500">{note}</div>}
    </div>
  )
}

/** One measure, three categories: horizontal bars, one colour, direct value labels, hover title. */
function PrecisionBars({ ranking, k }: { ranking: Record<string, Ranking>; k: number }) {
  const key = `precision@${k}`
  return (
    <div className="space-y-2" role="img" aria-label={`Precision at ${k} by method`}>
      {METHODS.map(([m, label]) => {
        const v = ranking[m][key]
        return (
          <div key={m} className="grid grid-cols-[7rem_1fr_3rem] items-center gap-3 text-sm" title={`${label}: precision@${k} = ${v.toFixed(2)}`}>
            <span className="text-slate-700">{label}</span>
            <div className="h-5 rounded-r bg-slate-100">
              <div className="h-5 rounded-r-[4px]" style={{ width: `${v * 100}%`, background: SERIES_1 }} />
            </div>
            <span className="font-semibold tabular-nums text-slate-900">{v.toFixed(2)}</span>
          </div>
        )
      })}
    </div>
  )
}

function RankingTable({ ranking }: { ranking: Record<string, Ranking> }) {
  const cols = Object.keys(ranking.hybrid)
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-right text-sm">
        <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
          <tr><th className="py-2 text-left">Method</th>{cols.map((c) => <th key={c} className="px-2">{c.replace('_', ' ')}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-slate-100 tabular-nums">
          {METHODS.map(([m, label]) => (
            <tr key={m} className={m === 'hybrid' ? 'font-semibold' : ''}>
              <td className="py-1.5 text-left">{label}</td>
              {cols.map((c) => <td key={c} className="px-2">{ranking[m][c].toFixed(2)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function Metrics() {
  const [data, setData] = useState<MetricsResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    api.get<MetricsResponse>('/metrics').then((r) => setData(r.data)).catch((e) => setError(errorMessage(e)))
  }, [])
  if (error) return <ErrorNote message={error} />
  if (!data) return <Spinner />
  const d = data.detection_eval
  const head = d?.per_seed.find((s) => s.seed === d.headline.seed)
  const sign = (x: number) => `${x >= 0 ? '+' : ''}${x.toFixed(1)}%`

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Metrics</h1>
        <p className="text-sm text-slate-600">From the committed evaluation scripts (<code>backend/evals/</code>). Numbers are measured, not estimated.</p>
      </div>

      {d && head && (
        <>
          <div className="rounded-lg bg-white p-6 shadow-sm ring-1 ring-slate-200">
            <div className="text-sm text-slate-500">Precision@{d.headline.k} improvement, hybrid vs rules only (held-out seed {d.headline.seed})</div>
            <div className="mt-1 text-5xl font-semibold">{sign(d.headline.relative_precision_improvement_pct)}</div>
            <div className="mt-2 text-sm text-slate-600">
              {d.headline.rules_only_precision.toFixed(2)} → {d.headline.hybrid_precision.toFixed(2)} on {head.accounts} accounts,
              {' '}{head.transactions.toLocaleString()} transactions, {head.suspicious_accounts} planted suspicious accounts.
              Mean over {d.per_seed.length} seeds: {sign(d.headline.mean_over_seeds_relative_improvement_pct)}.
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label={`Rules-only precision@${d.headline.k}`} value={d.headline.rules_only_precision.toFixed(2)} />
            <Stat label={`Hybrid precision@${d.headline.k}`} value={d.headline.hybrid_precision.toFixed(2)} />
            <Stat label="Average precision, rules → hybrid" value={`${head.ranking.rules_only.average_precision.toFixed(2)} → ${head.ranking.hybrid.average_precision.toFixed(2)}`} />
            {data.citation_eval
              ? <Stat label="AI findings with verified citations" value={`${(data.citation_eval.verified_ratio * 100).toFixed(0)}%`}
                  note={`${data.citation_eval.verified_findings}/${data.citation_eval.findings} findings across ${data.citation_eval.cases} cases`} />
              : <Stat label="AI findings with verified citations" value="—" note="run evals/citation_eval.py" />}
          </div>

          <Card title={`Precision@${d.headline.k} by method (seed ${d.headline.seed})`}>
            <PrecisionBars ranking={head.ranking} k={d.headline.k} />
          </Card>
          <Card title={`Ranking quality, seed ${d.headline.seed}`}><RankingTable ranking={head.ranking} /></Card>
          <Card title={`Ranking quality, mean over ${d.per_seed.length} seeds`}><RankingTable ranking={d.mean_over_seeds} /></Card>
          <Card title="Alert sets">
            <table className="w-full text-right text-sm tabular-nums">
              <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
                <tr><th className="py-2 text-left">Policy</th><th>Alerts</th><th>True positives</th><th>Precision</th><th>Recall</th></tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {Object.entries(head.alert_sets).map(([name, a]) => (
                  <tr key={name}><td className="py-1.5 text-left">{name}</td><td>{a.alerts}</td><td>{a.true_positives}</td><td>{a.precision.toFixed(2)}</td><td>{a.recall.toFixed(2)}</td></tr>
                ))}
              </tbody>
            </table>
          </Card>
        </>
      )}

      <Card title="Live system">
        <div className="grid gap-4 text-sm sm:grid-cols-3">
          <div><div className="text-slate-500">Alerts by priority</div>
            {Object.entries(data.live.alerts_by_priority).map(([k, v]) => <div key={k}>{k}: <strong>{v}</strong></div>)}</div>
          <div><div className="text-slate-500">Cases by status</div>
            {Object.entries(data.live.cases_by_status).map(([k, v]) => <div key={k}>{k.replace('_', ' ')}: <strong>{v}</strong></div>)}</div>
          <div><div className="text-slate-500">Analyst decisions</div>
            <div><strong>{data.live.decisions}</strong> recorded, {data.live.analyst_agreed_with_ai} agreed with the AI</div></div>
        </div>
      </Card>
    </div>
  )
}
