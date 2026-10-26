"""DEC05 retention CLI contract."""

import json

import pytest

from scripts import purge_dec05_retention as cli


def test_cli_rejects_invalid_batch_and_run_bounds(capsys):
    assert cli.main(["--domain", "identity", "--batch-size", "0"]) == 2
    assert "batch-size" in capsys.readouterr().err

    assert cli.main(["--domain", "identity", "--max-batches", "1001"]) == 2
    assert "max-batches" in capsys.readouterr().err


def test_cli_dry_run_calls_one_batch_and_prints_json(monkeypatch, capsys):
    calls = []

    def fake_identity(**kwargs):
        calls.append(kwargs)
        return {
            "auth_sessions": 2,
            "platform_sessions": 1,
            "auth_challenges": 3,
        }

    monkeypatch.setattr(cli, "purge_identity_retention", fake_identity)
    code = cli.main(
        [
            "--domain",
            "identity",
            "--batch-size",
            "10",
            "--max-batches",
            "5",
            "--dry-run",
        ]
    )

    assert code == 0
    assert len(calls) == 1
    assert calls[0]["retain_days"] == 30
    assert calls[0]["batch_size"] == 10
    assert calls[0]["dry_run"] is True
    report = json.loads(capsys.readouterr().out)
    assert report["domain"] == "identity"
    assert report["dry_run"] is True
    assert report["batches"] == {"identity": 1}
    assert report["deleted"] == {
        "auth_sessions": 2,
        "platform_sessions": 1,
        "auth_challenges": 3,
    }


def test_cli_all_stops_on_empty_batch_and_uses_default_retention(
    monkeypatch,
    capsys,
):
    responses = {
        "identity": iter(
            [
                {"auth_sessions": 1},
                {"auth_sessions": 0},
            ]
        ),
        "support": iter(
            [
                {"support_sessions": 0},
            ]
        ),
        "audit": iter(
            [
                {"audit_logs": 0},
            ]
        ),
        "keywords": iter(
            [
                {"keyword_hits": 0},
            ]
        ),
    }
    seen = []

    def fake(name):
        def _run(**kwargs):
            retain_days = kwargs.get(
                "retain_days",
                kwargs.get("hit_retain_days"),
            )
            seen.append((name, retain_days))
            return next(responses[name])

        return _run

    monkeypatch.setattr(cli, "purge_identity_retention", fake("identity"))
    monkeypatch.setattr(cli, "purge_support_retention", fake("support"))
    monkeypatch.setattr(cli, "purge_audit_retention", fake("audit"))
    monkeypatch.setattr(cli, "purge_keyword_retention", fake("keywords"))

    assert cli.main(["--domain", "all"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["batches"] == {
        "identity": 2,
        "support": 1,
        "audit": 1,
        "keywords": 1,
    }
    assert report["deleted"] == {
        "auth_sessions": 1,
        "support_sessions": 0,
        "audit_logs": 0,
        "keyword_hits": 0,
    }
    assert seen == [
        ("identity", 30),
        ("identity", 30),
        ("support", 90),
        ("audit", 365),
        ("keywords", 90),
    ]


def test_cli_returns_two_when_domain_fails(monkeypatch, capsys):
    def fail(**kwargs):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(cli, "purge_identity_retention", fail)
    assert cli.main(["--domain", "identity"]) == 2
    assert "database unavailable" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("retain_days", "batch_size"),
    [(0, 1), (1, 0), (1, 10_001)],
)
def test_cli_rejects_invalid_retention_and_batch(
    retain_days: int,
    batch_size: int,
):
    code = cli.main(
        [
            "--domain",
            "identity",
            "--retain-days",
            str(retain_days),
            "--batch-size",
            str(batch_size),
        ]
    )
    assert code == 2
