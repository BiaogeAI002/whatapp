from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]


def test_review_register_records_current_private_download_slice_as_unmerged():
    text = (ROOT / "docs/delivery/REVIEW-APPROVAL-REGISTER.md").read_text(
        encoding="utf-8"
    )
    assert "`feat/f20.02b2a-private-file-download`" in text
    assert "REV-024" in text
    assert "F20.02-B2A" in text
    assert "independent review pending" in text
