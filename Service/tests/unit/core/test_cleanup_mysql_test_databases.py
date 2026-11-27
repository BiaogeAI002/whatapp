import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts import cleanup_mysql_test_databases as cleanup  # noqa: E402

SAMPLES = ("zzchk_a_test", "xvconv_b_test", "wa_c_test", "notadb")


def build_root(tmp_path: Path) -> Path:
    root = tmp_path / "schemas"
    root.mkdir()
    for name in SAMPLES:
        (root / name).mkdir()
    return root


def test_scan_matches_any_test_suffix_not_only_wa(tmp_path):
    """候选必须按“以 _test 结尾”判定，不能只认 wa_ 前缀。

    判据用**未来 cutoff**，不依赖 mtime/ctime：scan() 的入选条件是
    max(mtime, ctime) < cutoff，而 touch 之类的操作必然刷新 ctime，
    把时间往前拨的样本永远进不了候选（2026-11-27 实测 0/0）。
    """
    root = build_root(tmp_path)
    got = sorted(schema.name for schema in cleanup.scan(root, time.time() + 60))
    assert got == ["wa_c_test", "xvconv_b_test", "zzchk_a_test"], got
    assert "notadb" not in got


def test_schema_re_accepts_non_wa_prefix_and_rejects_non_test_suffix():
    assert cleanup.SCHEMA_RE.fullmatch("xvconv_1795783345_test")
    assert cleanup.SCHEMA_RE.fullmatch("zzchk_a_test")
    assert cleanup.SCHEMA_RE.fullmatch("wa_xdist_x_test_gw0_test")
    assert not cleanup.SCHEMA_RE.fullmatch("notadb")
    assert not cleanup.SCHEMA_RE.fullmatch("wa_skeleton")


def test_dry_run_reports_eligible_count_and_skips_active(tmp_path, monkeypatch, capsys):
    """端到端走 main()：3 个候选、wa_c_test 因 active 被 skip、eligible_count=2、不改任何目录。

    cutoff 是 main() 内部按“现在 - older_than_hours”算的，样本的 ctime 是刚刚，
    所以这里把模块里的 time.time 假到 1 小时后，让 cutoff 落在 ctime 之后。
    这样判据不随真实时钟漂移，也不需要用 touch 改时间。
    """
    root = build_root(tmp_path)
    real_time = time.time
    monkeypatch.setattr(cleanup.time, "time", lambda: real_time() + 3600)
    monkeypatch.setattr(
        sys,
        "argv",
        ["cleanup_mysql_test_databases", "--root", str(root),
         "--offline-active", "wa_c_test", "--older-than-hours", "0.01"],
    )

    assert cleanup.main() == 0
    out = capsys.readouterr().out

    assert "eligible_count=2 " in out, out
    assert "DRY_RUN: no directories changed" in out, out
    assert "zzchk_a_test\t" in out and "eligible" in out
    assert "xvconv_b_test\t" in out
    assert "wa_c_test\t" in out and "skip-active" in out
    assert "notadb" not in out


def test_offline_active_accepts_non_wa_names():
    """--offline-active 的校验也用 SCHEMA_RE；放宽后必须接受非 wa_ 名字。"""
    assert cleanup.SCHEMA_RE.fullmatch("zzchk_a_test")
