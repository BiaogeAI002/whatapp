"""Dry-run or explicitly authorized one-recipient template probe."""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import urllib.error
import urllib.request
from typing import Any


class ProbeConfigurationError(ValueError):
    pass


def _hash_recipient(recipient: str) -> str:
    return hashlib.sha256(recipient.encode()).hexdigest()[:12]


def build_send_payload(
    template_name: str,
    language: str,
    components: list[dict[str, Any]],
    *,
    recipient: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "name": template_name,
        "language": language,
        "components": components,
    }
    if recipient is not None:
        payload["number"] = recipient
    return payload


def run_probe(
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    instance: str,
    test_recipient: str | None,
    template_name: str,
    language: str,
    components: list[dict[str, Any]],
    allow_provider_write: bool,
) -> dict[str, Any]:
    if allow_provider_write and not test_recipient:
        raise ProbeConfigurationError("controlled test recipient is required")
    if test_recipient and not allow_provider_write:
        raise ProbeConfigurationError("--allow-provider-write is required")
    if allow_provider_write and (not base_url or not api_key):
        raise ProbeConfigurationError("base URL and API key are required")
    schema_hash = hashlib.sha256(
        json.dumps(components, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    if not allow_provider_write:
        payload = build_send_payload(template_name, language, components)
        return {
            "mode": "dry_run",
            "instance": instance,
            "payload_shape": {
                "name": payload["name"],
                "language": payload["language"],
                "component_count": len(payload["components"]),
            },
            "components_schema_hash": schema_hash,
            "provider_writes_performed": False,
        }
    payload = build_send_payload(
        template_name,
        language,
        components,
        recipient=test_recipient,
    )
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/message/sendTemplate/{instance}",
        data=json.dumps(payload).encode(),
        headers={"apikey": api_key or "", "Content-Type": "application/json"},
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    status = 0
    body = None
    try:
        with opener.open(request, timeout=30) as response:
            status = response.status
            body = json.load(response)
    except urllib.error.HTTPError as exc:
        status = exc.code
        try:
            body = json.load(exc)
        except (
            json.JSONDecodeError,
            UnicodeDecodeError,
            http.client.HTTPException,
            OSError,
        ):
            body = None
    except (
        http.client.HTTPException,
        urllib.error.URLError,
        TimeoutError,
        OSError,
    ):
        # The POST may already have reached the provider; keep the write result
        # visible while reducing transport and read failures to status 0.
        body = None
    key = (
        body.get("key")
        if isinstance(body, dict) and isinstance(body.get("key"), dict)
        else {}
    )
    return {
        "mode": "provider_write",
        "instance": instance,
        "recipient_sha256_12": _hash_recipient(test_recipient),
        "status": status,
        "external_message_id_present": isinstance(key.get("id"), str),
        "components_schema_hash": schema_hash,
        "provider_writes_performed": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url")
    parser.add_argument("--api-key-env", default="EVOLUTION_API_KEY")
    parser.add_argument("--instance", required=True)
    parser.add_argument("--test-recipient")
    parser.add_argument("--template-name", required=True)
    parser.add_argument("--language", required=True)
    parser.add_argument("--components-json", default="[]")
    parser.add_argument("--allow-provider-write", action="store_true")
    args = parser.parse_args()
    api_key = os.environ.get(args.api_key_env) if args.allow_provider_write else None
    result = run_probe(
        base_url=args.base_url,
        api_key=api_key,
        instance=args.instance,
        test_recipient=args.test_recipient,
        template_name=args.template_name,
        language=args.language,
        components=json.loads(args.components_json),
        allow_provider_write=args.allow_provider_write,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
