"""Dry-run or explicitly authorized one-recipient template probe."""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any

_CONTROLLED_E164 = re.compile(r"^\+?[1-9]\d{7,14}$")


class ProbeConfigurationError(ValueError):
    pass


def _hash_identifier(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:12]


def _require_uuid(value: str | None, label: str) -> str:
    if not value or not value.strip():
        raise ProbeConfigurationError(f"{label} is required")
    try:
        uuid.UUID(value)
    except ValueError as exc:
        raise ProbeConfigurationError(f"{label} must be a UUID") from exc
    return value


def _validate_write_configuration(
    *,
    base_url: str | None,
    api_key: str | None,
    tenant_id: str | None,
    connection_id: str | None,
    approval_ref: str | None,
    test_recipient: str | None,
) -> tuple[str, str, str, str, str, str]:
    _require_uuid(tenant_id, "tenant ID")
    _require_uuid(connection_id, "connection ID")
    if not approval_ref or not approval_ref.strip():
        raise ProbeConfigurationError("approval reference is required")
    if not test_recipient or not test_recipient.strip():
        raise ProbeConfigurationError("controlled test recipient is required")
    if not _CONTROLLED_E164.fullmatch(test_recipient):
        raise ProbeConfigurationError(
            "controlled test recipient must be E.164"
        )
    if not base_url or not api_key or not api_key.strip():
        raise ProbeConfigurationError("base URL and API key are required")
    parsed_url = urllib.parse.urlsplit(base_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
        raise ProbeConfigurationError(
            "base URL must be an absolute HTTP(S) URL"
        )
    return base_url, api_key, tenant_id, connection_id, approval_ref, test_recipient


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
    tenant_id: str | None = None,
    connection_id: str | None = None,
    approval_ref: str | None = None,
) -> dict[str, Any]:
    if test_recipient and not allow_provider_write:
        raise ProbeConfigurationError("--allow-provider-write is required")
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
    (
        base_url,
        api_key,
        tenant_id,
        connection_id,
        approval_ref,
        test_recipient,
    ) = _validate_write_configuration(
        base_url=base_url,
        api_key=api_key,
        tenant_id=tenant_id,
        connection_id=connection_id,
        approval_ref=approval_ref,
        test_recipient=test_recipient,
    )
    payload = build_send_payload(
        template_name,
        language,
        components,
        recipient=test_recipient,
    )
    encoded_instance = urllib.parse.quote(instance, safe="")
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/message/sendTemplate/{encoded_instance}",
        data=json.dumps(payload).encode(),
        headers={"apikey": api_key, "Content-Type": "application/json"},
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
        "tenant_sha256_12": _hash_identifier(tenant_id),
        "connection_sha256_12": _hash_identifier(connection_id),
        "approval_ref_sha256_12": _hash_identifier(approval_ref),
        "recipient_sha256_12": _hash_identifier(test_recipient),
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
    parser.add_argument("--tenant-id")
    parser.add_argument("--connection-id")
    parser.add_argument("--approval-ref")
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
        tenant_id=args.tenant_id,
        connection_id=args.connection_id,
        approval_ref=args.approval_ref,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
