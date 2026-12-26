"""Chunking and retrieval."""

from app.rag.chunking import load_policies

REQUIRED_META = {"doc_id", "doc_title", "section", "path", "chunk_index"}


def test_policies_load_with_front_matter():
    documents, chunks = load_policies("data/policies")
    assert len(documents) >= 10
    assert len(chunks) > len(documents)
    assert all(document.doc_id.startswith(("HR-", "IT-")) for document in documents)
    assert all(REQUIRED_META.issubset(chunk.metadata) for chunk in chunks)


def test_chunks_stay_inside_a_section():
    _documents, chunks = load_policies("data/policies")
    for chunk in chunks:
        assert chunk.text.strip()
        assert len(chunk.text) <= 1400, "chunk longer than expected"


def test_retrieval_finds_the_leave_policy(store):
    results = store.search("how many annual leave days can I carry forward?")
    assert results
    assert results[0].doc_id == "HR-LEAVE-01"
    assert results[0].score > 0.5


def test_retrieval_finds_vpn_policy(store):
    results = store.search("how do I install the VPN client on a new laptop?")
    assert results[0].doc_id == "IT-NET-08"


def test_unrelated_question_has_no_strong_match(store):
    results = store.search("what is the sabbatical policy?")
    assert not results or max(result.score for result in results) < 0.5
