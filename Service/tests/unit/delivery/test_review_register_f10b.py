from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]


def test_review_register_records_current_reviewed_slices():
    text = (ROOT / "docs/delivery/REVIEW-APPROVAL-REGISTER.md").read_text(
        encoding="utf-8"
    )
    assert "| 当前分支 | `main` |" in text
    assert "67646435c61e0c61f16a7d16bd42c6b595a0e8bb" in text
    assert "origin/main" in text
    assert "尚未推送" in text
    assert "REV-046" in text
    assert "F08.03-A" in text
    assert "REV-045" in text
    assert "F05.03-A" in text
    assert "REV-044" in text
    assert "F21.02-H1C-A" in text
    assert "REV-043" in text
    assert "F21.02-I" in text
    assert "REV-040" in text
    assert "REV-041" in text
    assert "F21.02-G" in text
    assert "REV-042" in text
    assert "F21.02-H1A" in text
    assert "F21.02-H1B" in text
    assert "T14-A" in text
    assert "REV-039" in text
    assert "F21.01-D" in text
    assert "REV-038" in text
    assert "F21.01-C" in text
    assert "REV-037" in text
    assert "F21.01-B" in text
    assert "REV-036" in text
    assert "F21.02-F-A" in text
    assert "REV-033" in text
    assert "F21.03-B1" in text
    assert "REV-030" in text
    assert "F21.02-C" in text
    assert "REV-029" in text
    assert "F21.02-B" in text
    assert "REV-028" in text
    assert "F21.02-A" in text
    assert "local accepted 2026-10-28" in text
    assert "local accepted 2026-10-27" in text
    assert "merged to local main 2026-11-01" in text
