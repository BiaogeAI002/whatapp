from pathlib import Path


ROOT = Path(__file__).resolve().parents[4]


def test_review_register_records_f10b_as_unmerged():
    text = (ROOT / "docs/delivery/REVIEW-APPROVAL-REGISTER.md").read_text(
        encoding="utf-8"
    )
    assert "`feat/f10.01b-file-contact-import`" in text
    assert "REV-019" in text
    assert "F10.01-B" in text
    assert "independent review pending" in text
