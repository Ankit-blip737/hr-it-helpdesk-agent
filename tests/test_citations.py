"""Citation extraction and validation."""

from app.guardrails.citations import extract_citations, strip_unknown_citations, validate_citations

KNOWN = {"HR-LEAVE-01", "IT-NET-08"}


def test_extracts_doc_and_section():
    citations = extract_citations("You get 24 days [HR-LEAVE-01 §2. Annual (earned) leave].")
    assert len(citations) == 1
    assert citations[0].doc_id == "HR-LEAVE-01"
    assert citations[0].section.startswith("2.")


def test_deduplicates():
    text = "[HR-LEAVE-01 §2] and again [HR-LEAVE-01 §2]"
    assert len(extract_citations(text)) == 1


def test_unknown_document_is_flagged_and_stripped():
    answer = "VPN needs a ticket [IT-NET-08 §2] but also [HR-FAKE-99 §1]."
    report = validate_citations(answer, KNOWN)
    assert [citation.doc_id for citation in report.valid] == ["IT-NET-08"]
    assert [citation.doc_id for citation in report.unknown] == ["HR-FAKE-99"]
    cleaned = strip_unknown_citations(answer, KNOWN)
    assert "HR-FAKE-99" not in cleaned
    assert "IT-NET-08" in cleaned


def test_missing_citation_is_reported():
    report = validate_citations("You get 24 days of annual leave.", KNOWN)
    assert report.missing is True
