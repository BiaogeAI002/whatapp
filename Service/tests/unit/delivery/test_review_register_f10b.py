from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]


def test_review_register_records_current_download_slice_as_unmerged():
    text = (ROOT / "docs/delivery/REVIEW-APPROVAL-REGISTER.md").read_text(
        encoding="utf-8"
    )
    assert "`feat/f20.01b-f10.01c-import-error-download`" in text
    assert "REV-020" in text
    assert "F20.01-B / F10.01-C" in text
    assert "independent review pending" in text
