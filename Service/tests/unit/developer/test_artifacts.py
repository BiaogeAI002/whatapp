"""F08.03-A reviewed developer artifact loading."""

import json
from hashlib import sha256

from app.modules.developer.artifacts import load_demo, load_specification


def test_specification_is_fixed_version_controlled_artifact():
    artifact = load_specification()

    assert artifact.filename == "whatsapp-platform-openapi-3.1.json"
    assert artifact.sha256 == sha256(artifact.content).hexdigest()
    assert artifact.etag == f'"sha256:{artifact.sha256}"'
    assert json.loads(artifact.content)["openapi"].startswith("3.")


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
