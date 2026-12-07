import re

import pytest

from app.rag.chunker import load_policy_chunks, parse_document


def test_policy_corpus_chunks_have_stable_unique_ids():
    chunks = load_policy_chunks()
    assert len(chunks) >= 20
    assert len({c.doc_id for c in chunks}) >= 8
    for c in chunks:
        assert re.fullmatch(r"POL-[A-Z]+-\d{2}", c.id)
        assert c.id.startswith(c.doc_id + "-")
        assert 30 <= c.word_count <= 220, c.id  # small, focused sections cite precisely
    assert {"POL-STRUCT-02", "POL-SANC-02", "POL-STR-02"} <= {c.id for c in chunks}


def test_parse_document_rejects_foreign_section_ids():
    doc = "---\ndoc_id: POL-A\ntitle: A\n---\n## [POL-B-01] Wrong\ntext"
    with pytest.raises(ValueError):
        parse_document(doc)
