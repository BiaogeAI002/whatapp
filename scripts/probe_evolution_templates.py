"""Read-only probe for Evolution API v2.3.7 message-template capability."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class ProbeResponse:
    status: int
    payload: Any


def request_json(
    method: str,
    url: str,
    api_key: str | None,
    timeout: float,
) -> ProbeResponse:
    """执行只读 JSON 请求，并保留供应商 HTTP 错误正文供能力判定。"""

    if method != "GET":
        raise ValueError("template probe only permits GET")
    headers = {"Accept": "application/json"}
    if api_key is not None:
        headers["apikey"] = api_key
    request = Request(url, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            status = response.status
            body = response.read()
    except HTTPError as exc:
        status = exc.code
        body = exc.read()
    except (URLError, TimeoutError) as exc:
        raise RuntimeError("Evolution endpoint unavailable") from exc
    try:
        payload = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        payload = {"_non_json_response_bytes": len(body)}
    return ProbeResponse(status, payload)


def _instance_rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict) and isinstance(payload.get("data"), list):
        rows = payload["data"]
    else:
        raise TypeError("Evolution fetchInstances response is not a list")
    return [row for row in rows if isinstance(row, dict)]


def _connection_status(row: dict[str, Any]) -> str | None:
    value = row.get("connectionStatus") or row.get("status")
    return value if isinstance(value, str) else None


def _instance_name(row: dict[str, Any]) -> str | None:
    value = row.get("name") or row.get("instanceName")
    if not value and isinstance(row.get("instance"), dict):
        value = row["instance"].get("instanceName")
    return value if isinstance(value, str) and value else None


def _instance_integration(row: dict[str, Any]) -> str | None:
    value = row.get("integration")
    if not value and isinstance(row.get("instance"), dict):
        value = row["instance"].get("integration")
    return value if isinstance(value, str) else None


def _name_hash(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()[:12]


def _safe_check(
    response: ProbeResponse,
    *,
    secrets: tuple[str, ...],
    instance_names: tuple[str, ...],
) -> dict[str, Any]:
    payload = response.payload if isinstance(response.payload, dict) else {}
    details = payload.get("details")
    details = details if isinstance(details, dict) else {}
    safe: dict[str, Any] = {
        "status": response.status,
        "error": payload.get("error"),
        "message": payload.get("message"),
        "provider_code": details.get("whatsapp_code"),
        "context": details.get("context"),
    }
    for key, value in safe.items():
        if not isinstance(value, str):
            continue
        for secret in secrets:
            if secret:
                value = value.replace(secret, "<redacted>")
        for instance_name in instance_names:
            value = value.replace(instance_name, "<instance>")
        safe[key] = value
    # 错误消息可能包含供应商 JID 或电话号码；证据只保留状态与上下文。
    if isinstance(safe["message"], str):
        safe["message"] = (
            "<redacted>"
            if "@" in safe["message"] or any(char.isdigit() for char in safe["message"])
            else safe["message"]
        )
    return safe


def run_probe(
    base_url: str,
    api_key: str,
    *,
    request: Any = None,
    missing_instance: str = "probe-no-such-instance",
    timeout_seconds: float = 10.0,
) -> dict[str, Any]:
    request_fn = request or request_json
    root = request_fn("GET", f"{base_url.rstrip('/')}/", api_key, timeout_seconds)
    instances_response = request_fn(
        "GET",
        f"{base_url.rstrip('/')}/instance/fetchInstances",
        api_key,
        timeout_seconds,
    )
    rows = _instance_rows(instances_response.payload)
    open_rows = [row for row in rows if _connection_status(row) == "open"]
    if not open_rows:
        raise RuntimeError("no open Evolution instance is available for template probe")
    target = open_rows[0]
    target_name = _instance_name(target)
    if target_name is None:
        raise RuntimeError("open Evolution instance has no instance name")
    encoded_name = quote(target_name, safe="")
    template_path = f"{base_url.rstrip('/')}/template/find/{encoded_name}"
    missing_path = (
        f"{base_url.rstrip('/')}/template/find/{quote(missing_instance, safe='')}"
    )
    no_auth = request_fn("GET", template_path, None, timeout_seconds)
    invalid_auth = request_fn(
        "GET", template_path, "invalid-probe-key", timeout_seconds
    )
    valid_auth = request_fn("GET", template_path, api_key, timeout_seconds)
    missing = request_fn("GET", missing_path, api_key, timeout_seconds)

    integration = _instance_integration(target)
    name_set = (_instance_name(row) or "" for row in rows)
    instance_names = (target_name, missing_instance, *name_set)
    secrets = (api_key, "invalid-probe-key")
    checks = {
        "root": _safe_check(root, secrets=secrets, instance_names=instance_names),
        "no_auth": _safe_check(
            no_auth, secrets=secrets, instance_names=instance_names
        ),
        "invalid_auth": _safe_check(
            invalid_auth, secrets=secrets, instance_names=instance_names
        ),
        "valid_auth": _safe_check(
            valid_auth, secrets=secrets, instance_names=instance_names
        ),
        "missing_instance": _safe_check(
            missing, secrets=secrets, instance_names=instance_names
        ),
    }
    is_baileys = integration == "WHATSAPP-BAILEYS"
    template_read = (
        "unsupported_on_baileys_instance"
        if is_baileys or valid_auth.status >= 400
        else "returns_provider_native_template_list"
    )
    return {
        "status": "observed",
        "scope": {
            "methods": ["GET"],
            "provider_writes_performed": False,
        },
        "evolution": {
            "version": root.payload.get("version")
            if isinstance(root.payload, dict)
            else None,
            "instance_count": len(rows),
            "open_instance_count": len(open_rows),
        },
        "target": {
            "instance_name_sha256_12": _name_hash(target_name),
            "connection_status": _connection_status(target),
            "integration": integration,
            "business_id_present": bool(target.get("businessId")),
        },
        "checks": checks,
        "capabilities": {
            "template_read": template_read,
            "template_send": (
                "unsupported_on_baileys_instance"
                if is_baileys
                else "business_loader_present_not_exercised"
            ),
            "template_sync": "not_exposed_by_v2.3.7",
            "template_pagination": "not_exposed",
            "template_response_fields": (
                "unverified_without_whatsapp_business_instance"
            ),
        },
        "source_contract": {
            "find": {
                "method": "GET",
                "path": "/template/find/{instanceName}",
                "upstream": (
                    "GET {WA_BUSINESS.URL}/{WA_BUSINESS.VERSION}/"
                    "{businessId}/message_templates"
                ),
                "response": "response.data returned unchanged",
            },
            "send": {
                "method": "POST",
                "path": "/message/sendTemplate/{instanceName}",
                "required": ["name", "language"],
                "optional": ["number", "components", "webhookUrl"],
            },
            "business_loader": {
                "template": ["name", "language", "components"],
                "options": [
                    "delay",
                    "quoted",
                    "linkPreview",
                    "mentionsEveryOne",
                    "mentioned",
                    "webhookUrl",
                ],
            },
            "baileys_loader": {
                "result": "Method not available in the Baileys service"
            },
            "write_routes_not_called": [
                "POST /template/create/{instanceName}",
                "POST /template/edit/{instanceName}",
                "DELETE /template/delete/{instanceName}",
                "POST /message/sendTemplate/{instanceName}",
            ],
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--base-url",
        default=os.environ.get("EVOLUTION_BASE_URL", "http://127.0.0.1:8201"),
    )
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    api_key = os.environ.get("EVOLUTION_API_KEY")
    if not api_key:
        raise SystemExit("EVOLUTION_API_KEY is required")
    result = run_probe(args.base_url, api_key, timeout_seconds=args.timeout)
    serialized = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized, encoding="utf-8")
    else:
        print(serialized, end="")


if __name__ == "__main__":
    main()
