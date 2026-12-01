"""F08.03-A reviewed developer artifact loading."""

import json
from hashlib import sha256
from pathlib import Path

import pytest

from app.modules.developer import artifacts
from app.modules.developer.artifacts import load_demo, load_specification


def test_specification_is_fixed_version_controlled_artifact():
    artifact = load_specification()

    assert artifact.filename == "whatsapp-platform-openapi-3.1.json"
    assert artifact.sha256 == sha256(artifact.content).hexdigest()
    assert artifact.etag == f'"sha256:{artifact.sha256}"'
    assert json.loads(artifact.content)["openapi"].startswith("3.")


def test_specification_preserves_file_bytes_and_etag_changes_with_trailing_lf(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(artifacts, "_REPOSITORY_ROOT", tmp_path)
    spec = tmp_path / "docs" / "api" / "OPENAPI-31.json"
    spec.parent.mkdir(parents=True)
    compact = b'{"openapi":"3.1.0","paths":{}}'
    with_lf = compact + b"\n"
    assert json.loads(compact) == json.loads(with_lf)

    etags = []
    for payload in (compact, with_lf):
        spec.write_bytes(payload)
        artifact = load_specification()
        assert artifact.content == spec.read_bytes() == payload
        assert artifact.etag == f'"sha256:{sha256(payload).hexdigest()}"'
        etags.append(artifact.etag)
    assert etags[0] != etags[1]


def test_missing_specification_reports_public_filename_and_preserves_cause(tmp_path, monkeypatch):
    monkeypatch.setattr(artifacts, "_REPOSITORY_ROOT", tmp_path)

    with pytest.raises(RuntimeError) as error:
        load_specification()

    assert "whatsapp-platform-openapi-3.1.json" in str(error.value)
    assert isinstance(error.value.__cause__, FileNotFoundError)


def test_specification_directory_reports_public_name_and_preserves_cause(tmp_path, monkeypatch):
    monkeypatch.setattr(artifacts, "_REPOSITORY_ROOT", tmp_path)
    spec = tmp_path / "docs" / "api" / "OPENAPI-31.json"
    spec.mkdir(parents=True)

    with pytest.raises(RuntimeError) as error:
        load_specification()

    assert "whatsapp-platform-openapi-3.1.json" in str(error.value)
    cause = error.value.__cause__
    assert isinstance(cause, IsADirectoryError)
    assert Path(cause.filename) == spec


def test_missing_demo_reports_public_filename_and_preserves_source_path(tmp_path, monkeypatch):
    monkeypatch.setattr(artifacts, "_SERVICE_ROOT", tmp_path)

    with pytest.raises(RuntimeError) as error:
        load_demo()

    assert "whatsapp-platform-demo-f08.03a.json" in str(error.value)
    cause = error.value.__cause__
    assert isinstance(cause, FileNotFoundError)
    assert Path(cause.filename) == tmp_path / "contracts" / "developer-demo-f08.03a.json"


def test_demo_contains_placeholders_without_runtime_credentials():
    artifact = load_demo()
    body = json.loads(artifact.content)
    lowered = artifact.content.lower()

    assert body["version"] == "f08.03a"
    assert body["base_url"] == "/api/v1"
    assert body["read_connection"]["method"] == "GET"
    assert b"cookie" not in lowered
    assert b"phone" not in lowered
    assert b"secret" not in lowered
