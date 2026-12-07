"""Citation verification: every finding must cite ids that the agent's tools actually returned."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.agent.schemas import CaseFile

CITATION_RE = re.compile(r"^(TXN-\d+|POL-[A-Z]+-\d{2}|ACCOUNT-\d+)$")


@dataclass
class CitationReport:
    total_findings: int = 0
    verified_findings: int = 0
    unverified: dict[int, list[str]] = field(default_factory=dict)  # finding index -> bad citation ids
    str_unverified: list[str] = field(default_factory=list)

    @property
    def verified_ratio(self) -> float:
        return self.verified_findings / self.total_findings if self.total_findings else 0.0

    @property
    def all_verified(self) -> bool:
        return not self.unverified and not self.str_unverified


def verify_citations(case: CaseFile, evidence_ids: set[str]) -> CitationReport:
    """Mutates findings in place (sets `verified` / `unverified_citations`) and returns a report."""
    report = CitationReport(total_findings=len(case.findings))
    for i, f in enumerate(case.findings):
        bad = [c for c in f.citations if not CITATION_RE.match(c) or c not in evidence_ids]
        f.unverified_citations = bad
        f.verified = bool(f.citations) and not bad
        if f.verified:
            report.verified_findings += 1
        else:
            report.unverified[i] = bad or ["<no citation>"]
    report.str_unverified = [c for c in case.str_draft.citations if c not in evidence_ids]
    case.str_draft.unverified_citations = report.str_unverified
    return report
