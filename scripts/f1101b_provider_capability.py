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


def _extract_instance(
    payload: object,
    instance: str,
) -> dict[str, object] | None:
    if isinstance(payload, list):
        records = payload
    elif isinstance(payload, dict) and isinstance(payload.get("data"), list):
        records = payload["data"]
    else:
        return None
    for record in records:
        if not isinstance(record, dict):
            continue
        instance_details = record.get("instance")
        if isinstance(instance_details, dict):
            if instance_details.get("instanceName") == instance:
                return instance_details
            continue
        # Evolution v2 deployments differ between flat Wave2 records
        # (`name`) and older nested records (`instance.instanceName`).
        if record.get("name") == instance:
            return record
    return None


def _template_data_is_expected(payload: object) -> bool:
    return isinstance(payload, list) or (
        isinstance(payload, dict) and isinstance(payload.get("data"), list)
    )


def probe_provider(base_url: str, api_key: str, instance: str) -> dict[str, object]:
    encoded_instance = urllib.parse.quote(instance, safe="")
    instance_status, instance_payload = _get(
        base_url,
        api_key,
        "/instance/fetchInstances",
    )
    instance_details = _extract_instance(instance_payload, instance)
    integration_value = (
        instance_details.get("integration")
        if instance_details is not None
        else None
    )
    integration = (
        integration_value
        if isinstance(integration_value, str) and integration_value.strip()
        else None
    )
    business_id_value = (
        instance_details.get("businessId")
        if instance_details is not None
        else None
    )
    business_id_present = (
        None
        if instance_details is None
        else isinstance(business_id_value, str)
        and bool(business_id_value.strip())
    )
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
        and _template_data_is_expected(template_payload)
    ) or (
        template_status == 200
        and isinstance(template_payload, list)
    ):
        template_read = "available"
    elif "baileys" in template_text or "not available" in template_text:
        template_read = "unsupported"
    else:
        template_read = "unverified"

    return {
        "instance": instance,
        "instance_fetch_status": instance_status,
        "connection_state": connection_state,
        "connection_state_status": state_status,
        "template_read_status": template_status,
        "template_read": template_read,
        "template_send": "unverified",
        "integration": integration,
        "business_id_present": business_id_present,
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
