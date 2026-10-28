from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]


def test_review_register_records_current_dictionary_slice_as_unmerged():
    text = (ROOT / "docs/delivery/REVIEW-APPROVAL-REGISTER.md").read_text(
        encoding="utf-8"
    )
    assert "`feat/f20.03b-dictionaries`" in text
    assert "REV-026" in text
    assert "F20.03-B" in text
    assert "independent review pending" in text
