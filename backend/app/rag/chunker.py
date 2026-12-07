"""Split policy markdown into citable chunks: one chunk per `## [POL-XXX-NN] Title` section."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from app.core.config import DATA_DIR

POLICY_DIR = DATA_DIR / "policies"
SECTION_RE = re.compile(r"^## \[(?P<id>POL-[A-Z]+-\d{2})\]\s+(?P<title>.+)$", re.MULTILINE)
FRONT_RE = re.compile(r"^---\s*\n(?P<body>.*?)\n---\s*\n", re.DOTALL)


@dataclass(frozen=True)
class Chunk:
    id: str
    doc_id: str
    doc_title: str
    section_title: str
    content: str

    @property
    def embed_text(self) -> str:
        # Titles carry a lot of the meaning in short sections, so include them in what gets embedded.
        return f"{self.doc_title}. {self.section_title}. {self.content}"

    @property
    def word_count(self) -> int:
        return len(self.content.split())


def parse_document(text: str) -> list[Chunk]:
    front = FRONT_RE.match(text)
    if not front:
        raise ValueError("policy document is missing front matter")
    meta = dict(line.split(":", 1) for line in front["body"].splitlines() if ":" in line)
    doc_id, doc_title = meta["doc_id"].strip(), meta["title"].strip()
    matches = list(SECTION_RE.finditer(text))
    chunks = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = " ".join(text[m.end() : end].split())
        if not m["id"].startswith(doc_id + "-"):
            raise ValueError(f"section {m['id']} does not belong to document {doc_id}")
        chunks.append(Chunk(m["id"], doc_id, doc_title, m["title"].strip(), body))
    return chunks


def load_policy_chunks(policy_dir: Path = POLICY_DIR) -> list[Chunk]:
    chunks = [c for path in sorted(policy_dir.glob("*.md")) for c in parse_document(path.read_text("utf-8"))]
    ids = [c.id for c in chunks]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate policy section ids")
    return chunks
