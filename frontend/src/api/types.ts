export type Role = 'analyst' | 'viewer'
export interface User { email: string; full_name: string; role: Role }

export interface AlertSummary {
  id: number
  account_id: number
  account_number: string
  customer_name: string
  customer_type: string
  risk_score: number
  priority: 'HIGH' | 'MEDIUM' | 'LOW'
  rule_score: number
  anomaly_score: number
  status: string
  created_at: string
  rules: string[]
  case: { id: number; status: string; ai_recommendation: string | null } | null
}

export interface RuleHit { rule_id: string; severity: number; description: string; txn_ids: number[] }
export interface AlertDetail extends AlertSummary { features: Record<string, number>; rule_hits: RuleHit[] }

export interface Finding { claim: string; citations: string[]; verified: boolean | null; unverified_citations: string[] }
export interface CaseFile {
  summary: string
  findings: Finding[]
  risk_rationale: string
  recommended_action: 'ESCALATE' | 'DISMISS' | 'FILE_STR'
  confidence: 'low' | 'medium' | 'high'
  str_draft: { subject: string; activity_summary: string; grounds_for_suspicion: string; citations: string[]; unverified_citations: string[] }
  limitations: string | null
}
export interface Evidence { type: 'transaction' | 'policy' | 'account'; content: Record<string, unknown> }
export interface DecisionRec {
  id: number; action: string; reason: string; ai_recommendation: string | null; agreed_with_ai: boolean | null; created_at: string
}
export interface CaseFlags {
  prompt_injection: { source: string; patterns: string[]; excerpt: string }[]
  unverified_findings: number
  unverified_str_citations: string[]
  citation_verified_ratio: number
  output_issues: string[]
  no_tools_called: boolean
}
export interface CaseDetail {
  id: number
  status: string
  alert_id: number
  alert: { risk_score: number; priority: string; rule_score: number; anomaly_score: number }
  account: { id: number; account_number: string; customer_name: string; customer_type: string; occupation: string; kyc_risk: string }
  case_file: CaseFile | null
  ai_recommendation: string | null
  ai: { provider: string | null; model: string | null; prompt_version: string | null; disclaimer: string }
  flags: CaseFlags
  evidence: Record<string, Evidence>
  decisions: DecisionRec[]
  can_decide: boolean
}
export interface AuditEntry {
  id: number; ts: string; actor: string; action: string; entity_type: string; entity_id: string | null; metadata: Record<string, unknown>
}
