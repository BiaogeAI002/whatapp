from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]


def test_review_register_records_current_audit_slice_as_unmerged():
    text = (ROOT / "docs/delivery/REVIEW-APPROVAL-REGISTER.md").read_text(
        encoding="utf-8"
    )
    assert "`feat/f21.01a-audit-log-read`" in text
    assert "REV-027" in text
    assert "F21.01-A" in text
    assert "REV-026" in text
    assert "F20.03-B" in text
    assert "local accepted" in text
