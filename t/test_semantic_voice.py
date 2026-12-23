from opencommunity.extract.semantic_voice import rule_hints, validate


BLOCKS = [
    {"id": "p4", "page": 4, "locator": "https://example.com/minutes.pdf#page=4",
     "text": "Public Comment\nA resident asked about park spending. The Board reported the"},
    {"id": "p5", "page": 5, "locator": "https://example.com/minutes.pdf#page=5",
     "text": "proposed appropriation."},
]


def proposal(text, *, speaker=None, evidence=None, representation="official_summary"):
    return {"spans": [{"block": "p4", "text": text}], "speaker": speaker,
            "speaker_evidence": evidence, "representation": representation}


def test_grounded_cross_page_span():
    item = proposal(
        "The Board reported the", speaker="The Board",
        evidence={"block": "p4", "text": "The Board"}, representation="official_response",
    )
    item["spans"].append({"block": "p5", "text": "proposed appropriation."})
    rows, rejected = validate([item], BLOCKS, method="test")
    assert not rejected
    row = rows[0]
    assert row["review_status"] == "pending"
    assert row["identity_status"] == "unresolved"
    assert row["review_flags"] == ["review_continuation_boundary"]
    for span, block in zip(row["spans"], BLOCKS):
        start, end = span["input_span"]
        assert block["text"][start:end] == span["source_passage"]
        assert span["physical_page"] == block["page"]


def test_rejects_fabricated_and_ambiguous_proposals():
    blank = proposal("The Board invented this.")
    false_name = proposal("A resident asked", speaker="Jane", evidence={"block": "p4", "text": "A resident"})
    invented_quote = proposal("A resident asked", representation="direct_quotation_in_record")
    rows, rejected = validate(
        [blank, false_name, invented_quote, proposal("e")], BLOCKS, method="test",
    )
    assert not rows
    assert len(rejected) == 4


def test_rule_hints_preserve_offsets_without_supplanting_source():
    metadata = {"url": "https://example.com/minutes.pdf", "date": "2026-01-01",
                "jurisdiction": "Example", "body": "Example Board"}
    rows = rule_hints(BLOCKS, metadata)
    assert [row["representation"] for row in rows] == ["official_summary", "official_response"]
    start, end = rows[0]["span"]
    assert BLOCKS[0]["text"][start:end] == "A resident asked about park spending."


def test_flags_overlapping_proposals():
    rows, rejected = validate(
        [proposal("A resident asked"), proposal("A resident asked about park spending.")],
        BLOCKS, method="test",
    )
    assert not rejected
    assert all("review_overlapping_candidates" in row["review_flags"] for row in rows)
