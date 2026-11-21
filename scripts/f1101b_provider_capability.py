"""Read Evolution template capability without provider writes."""

from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.parse
import urllib.request

_TRANSPORT_FAILURE_STATUS = 0


def _get(base_url: str, api_key: str, path: str) -> tuple[int, object]:
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}{path}",
        headers={"apikey": api_key},
        method="GET",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=15) as response:
            status = response.status
            try:
                return status, json.load(response)
            except (json.JSONDecodeError, UnicodeDecodeError):
                return status, None
    except urllib.error.HTTPError as exc:
        try:
            payload = json.load(exc)
        except (json.JSONDecodeError, UnicodeDecodeError):
            payload = None
        return exc.code, payload
    except (urllib.error.URLError, OSError):
        return _TRANSPORT_FAILURE_STATUS, None


def probe_provider(base_url: str, api_key: str, instance: str) -> dict[str, object]:
    encoded_instance = urllib.parse.quote(instance, safe="")
    state_status, state_payload = _get(
        base_url,
        api_key,
        f"/instance/connectionState/{encoded_instance}",
    )
    template_status, template_payload = _get(
        base_url,
        api_key,
        f"/template/find/{encoded_instance}",
    )

    connection_state = None
    if isinstance(state_payload, dict):
        instance_payload = state_payload.get("instance")
        if isinstance(instance_payload, dict):
            state = instance_payload.get("state")
            if isinstance(state, str):
                connection_state = state

    template_text = json.dumps(template_payload, ensure_ascii=False).lower()
    if (
        template_status == 200
        and isinstance(template_payload, dict)
        and "error" not in template_payload
    ):
        template_read = "available"
    elif "baileys" in template_text or "not available" in template_text:
        template_read = "unsupported"
    else:
        template_read = "unverified"

    return {
        "instance": instance,
        "connection_state": connection_state,
        "connection_state_status": state_status,
        "template_read_status": template_status,
        "template_read": template_read,
        "template_send": "unverified",
        "integration": "unknown",
        "provider_writes_performed": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--api-key-env", default="EVOLUTION_API_KEY")
    parser.add_argument("--instance", required=True)
    args = parser.parse_args()

    api_key = os.environ.get(args.api_key_env)
    if not api_key:
        raise SystemExit(f"{args.api_key_env} is required")
    print(json.dumps(probe_provider(args.base_url, api_key, args.instance), indent=2))


if __name__ == "__main__":
    main()
