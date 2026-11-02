"""F20.02-B1 bounded cleanup CLI contract."""

import json

from scripts import cleanup_expired_files as cli


def test_cli_rejects_invalid_bounds_and_dry_run_processing(capsys):
    assert cli.main(["--batch-size", "0"]) == 2
    assert "batch-size" in capsys.readouterr().err

    assert cli.main(["--max-runs", "0"]) == 2
    assert "max-runs" in capsys.readouterr().err

    assert cli.main(["--dry-run", "--process-jobs"]) == 2
    assert "dry-run" in capsys.readouterr().err


def test_cli_dry_run_reports_candidates_without_processing(
    monkeypatch,
    capsys,
):
    calls: list[dict] = []

    def fake_enqueue(**kwargs):
        calls.append(kwargs)
        return {
            "candidates": 3,
            "enqueued": 0,
            "reused": 0,
            "skipped": 0,
        }

    monkeypatch.setattr(cli, "enqueue_expired_export_files", fake_enqueue)
    assert cli.main(["--dry-run", "--batch-size", "20"]) == 0

    report = json.loads(capsys.readouterr().out)
    assert len(calls) == 1
    assert calls[0]["batch_size"] == 20
    assert calls[0]["dry_run"] is True
    assert report == {
        "dry_run": True,
        "process_jobs": False,
        "runs": 1,
        "candidates": 3,
        "enqueued": 0,
        "reused": 0,
        "skipped": 0,
        "processed": 0,
    }


def test_cli_processes_until_bounded_empty_run(monkeypatch, capsys):
    enqueue_results = iter(
        [
            {
                "candidates": 2,
                "enqueued": 2,
                "reused": 0,
                "skipped": 0,
            },
            {
                "candidates": 1,
                "enqueued": 0,
                "reused": 0,
                "skipped": 0,
            },
            {
                "candidates": 0,
                "enqueued": 0,
                "reused": 0,
                "skipped": 0,
            },
        ]
    )
    process_results = iter([True, True, False])

    monkeypatch.setattr(
        cli,
        "enqueue_expired_export_files",
        lambda **kwargs: next(enqueue_results),
    )
    monkeypatch.setattr(
        cli,
        "run_file_delete_once",
        lambda **kwargs: next(process_results),
    )

    assert cli.main(["--process-jobs", "--max-runs", "5"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["runs"] == 3
    assert report["process_jobs"] is True
    assert report["enqueued"] == 2
    assert report["processed"] == 2
