import json
from pathlib import Path

import pytest

from opencommunity.extract.documentary_voice import extract_page
from opencommunity.extract.extractors.comments import PublicCommentExtractor

CASES = json.loads((Path(__file__).parent / "fixtures/documentary_voice/cases.json").read_text())


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_reviewed_document_windows(case):
    metadata = {key: value for key, value in case.items() if key not in {"id", "pages"}}
    for sample in case["pages"]:
        params = {key: value for key, value in sample.items() if key != "expected"}
        candidates = extract_page(**metadata, **params)
        assert [
            [c["attribution"], c["representation"], c["reader"], c["reporting_official"]]
            for c in candidates
        ] == sample["expected"]
        for candidate in candidates:
            assert candidate["source_passage"] in sample["text"]
            assert candidate["physical_page"] == sample["page"]
            assert candidate["source_anchor"] == sample.get(
                "source_anchor", f"{case['source_url']}#page={sample['page']}"
            )
            assert candidate["review_status"] == "pending"
            assert candidate["identity_status"] == "unresolved"
            if candidate["representation"] != "reviewed_transcript_excerpt":
                assert candidate["quoted_words"] is None


def test_legacy_diagnosis():
    control = "Alex Example, who resides at 123 Example Street, asked about site drainage."
    assert PublicCommentExtractor().extract(control)
    for name in ("lowell-two-turns", "dorr-letter-and-question", "lowell-email-and-anonymous"):
        case = next(case for case in CASES if case["id"] == name)
        assert PublicCommentExtractor().extract(case["pages"][0]["text"]) == []


def test_direct_quote_requires_explicit_quote_form():
    candidates = extract_page(
        'Public comment\nAlex Example: “Please keep the hearing open.”',
        page=3, source_url="https://example.com/record.pdf", meeting_date="2026-01-01",
        jurisdiction="Example",
    )
    assert candidates[0]["representation"] == "direct_quotation_in_record"
    assert candidates[0]["quoted_words"] == "Please keep the hearing open."


def test_inline_official_reply_has_its_own_exact_span():
    text = (
        "Public Comment\nA resident asked about park spending. "
        "The Board reported the proposed appropriation."
    )
    candidates = extract_page(
        text, page=2, source_url="https://example.com/minutes.pdf",
        meeting_date="2026-01-01", jurisdiction="Example",
    )
    assert [(c["attribution"], c["representation"]) for c in candidates] == [
        (None, "official_summary"), ("The Board", "official_response"),
    ]
    for candidate in candidates:
        start, end = candidate["input_span"]
        assert text[start:end] == candidate["source_passage"]
        assert candidate["identity_status"] == "unresolved"


def test_name_inside_direct_quote_is_not_a_new_speaker():
    text = 'Public Comment\nAlex Example: “The attachment arrived. Casey Example asked about it.”'
    candidates = extract_page(
        text, page=2, source_url="https://example.com/minutes.pdf",
        meeting_date="2026-01-01", jurisdiction="Example",
    )
    assert len(candidates) == 1
    assert candidates[0]["attribution"] == "Alex Example"
    assert candidates[0]["quoted_words"] == "The attachment arrived. Casey Example asked about it."
