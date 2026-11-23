"""Closed namespace registry for tenant configuration validation."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from app.core.errors import RESOURCE_NOT_FOUND, VALIDATION_FAILED
from app.modules.identity.services.common import ServiceError

BRANDING_KEYS = (
    "system_name",
    "description",
    "footer_text",
    "footer_link",
    "copyright",
    "filing_number",
)

_LIMITS = {
    "system_name": 80,
    "description": 500,
    "footer_text": 120,
    "footer_link": 500,
    "copyright": 200,
    "filing_number": 80,
}


@dataclass(frozen=True)
class NamespaceSpec:
    namespace: str
    keys: tuple[str, ...]
    read_permission: str
    write_permission: str
    validation_mode: str
    defaults: Callable[[str, str | None], dict[str, str]]
    normalize: Callable[[str, str], str]
    validate: Callable[[dict[str, str]], list[dict[str, str]]]
    safe_view: Callable[[dict[str, str]], dict[str, str]]


def _branding_defaults(tenant_name: str, tenant_description: str | None) -> dict[str, str]:
    return {
        "system_name": tenant_name,
        "description": tenant_description or "",
        "footer_text": "",
        "footer_link": "",
        "copyright": "",
        "filing_number": "",
    }


def _normalize(key: str, value: str) -> str:
    if key not in _LIMITS:
        raise ServiceError(RESOURCE_NOT_FOUND, "配置项不存在", status_code=404)
    return value.strip()


def _unsafe_control(value: str) -> bool:
    return any(
        (ord(char) < 32 and char not in "\n\r\t") or ord(char) == 127
        for char in value
    )


def _unsafe_url_control(value: str) -> bool:
    # URL 不承载多行正文：TAB/CR/LF 与 DEL 都不能作为页脚链接的一部分，
    # 避免下游解析器忽略控制字符后把展示文本与真实跳转目标拆开。
    return any(ord(char) < 32 or ord(char) == 127 for char in value)


def _safe_http_link(value: str) -> bool:
    if _unsafe_url_control(value):
        return False
    parsed = urlsplit(value)
    return (
        parsed.scheme in {"http", "https"}
        and bool(parsed.hostname)
        and parsed.username is None
        and parsed.password is None
    )


def _branding_validate(values: dict[str, str]) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []
    for key in BRANDING_KEYS:
        value = values.get(key)
        if not isinstance(value, str):
            errors.append({"field": key, "reason": "值必须是字符串"})
            continue
        if key != "footer_link" and _unsafe_control(value):
            errors.append({"field": key, "reason": "包含不支持的控制字符"})
            continue
        if len(value) > _LIMITS[key]:
            errors.append(
                {"field": key, "reason": f"不能超过 {_LIMITS[key]} 个字符"}
            )
    if not values.get("system_name", "").strip():
        errors.append({"field": "system_name", "reason": "系统名称不能为空"})
    footer_link = values.get("footer_link", "")
    if footer_link and not _safe_http_link(footer_link):
        errors.append(
            {"field": "footer_link", "reason": "必须是安全的 http 或 https URL"}
        )
    return errors


def _safe_view(values: dict[str, str]) -> dict[str, str]:
    return {key: values.get(key, "") for key in BRANDING_KEYS}


BRANDING = NamespaceSpec(
    namespace="branding",
    keys=BRANDING_KEYS,
    read_permission="settings.read",
    write_permission="settings.write",
    validation_mode="pure",
    defaults=_branding_defaults,
    normalize=_normalize,
    validate=_branding_validate,
    safe_view=_safe_view,
)

NAMESPACES = {BRANDING.namespace: BRANDING}


def namespace_spec(namespace: str) -> NamespaceSpec:
    spec = NAMESPACES.get(namespace)
    if spec is None:
        raise ServiceError(RESOURCE_NOT_FOUND, "配置命名空间不存在", status_code=404)
    return spec


def validate_key(spec: NamespaceSpec, key: str) -> None:
    if key not in spec.keys:
        raise ServiceError(VALIDATION_FAILED, "配置项不存在", status_code=422)
