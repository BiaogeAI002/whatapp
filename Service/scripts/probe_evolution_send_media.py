"""T04-C：Evolution v2.3.7 真实 ``sendMedia`` 能力探测。

只在 t03（Evolution 窗口）内运行；没有窗口时用 ``--not-run`` 记录原因，
不填 supported/unsupported、不伪造观测值。

用法：
    # 默认 dry：只校验参数并记录 dry_run，不发任何请求
    TMPDIR=/var/tmp uv run python scripts/probe_evolution_send_media.py \
        --connection <external_id> --recipient <test-number> --file <small.png>

    # 真发（t03 窗口内，向测试实例与测试收件人发一条小媒体）
    TMPDIR=/var/tmp uv run python scripts/probe_evolution_send_media.py \
        --connection <external_id> --recipient <test-number> --file <small.png> \
        --confirm-live-send

    # 无 t03 窗口：
    TMPDIR=/var/tmp uv run python scripts/probe_evolution_send_media.py \
        --not-run "t03 窗口未开放"

安全约束：
- 必须显式 ``--confirm-live-send`` 才真正发送；默认 dry，不建连接、不发请求；
- 默认只允许 loopback / 私有网段 / ``localhost`` / ``.local`` 主机，公网地址需
  ``--allow-any-host``（确为测试实例时才加）；
- 不写库、不改连接状态，只输出 JSON 并落 ``evidence/t04c-probe/``。

判定（artifact 里的 ``capability``）：
- 明确成功 → ``supported=true``、``capability="supported"``；
- 明确能力类 4xx（400/404/405/415/422/501）→ ``supported=false``、
  ``capability="unsupported"``；401/403/408/409/429 是认证/瞬时问题，不算能力否定；
- 超时 / 5xx / 网络不可达 / 结果模糊 → ``supported=null``、
  ``capability="unverified"``（**不得**写成 ``false``/``unsupported``）；
- ``not_run`` / ``dry_run`` / ``refused`` / ``error`` → ``capability=null``（未观测）。
"""

import argparse
import contextlib
import ipaddress
import json
import mimetypes
import os
import socket
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

_SERVICE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SERVICE_ROOT not in sys.path:
    sys.path.insert(0, _SERVICE_ROOT)

from app.core.config import Settings  # noqa: E402
from app.integrations.providers.base import (  # noqa: E402
    ProviderError,
    ProviderMediaSend,
)
from app.integrations.providers.evolution import EvolutionAdapter  # noqa: E402

# 明确表示「provider 拒绝这种能力/请求形状」的状态码；认证与限流不算能力否定。
_UNSUPPORTED_STATUS = {400, 404, 405, 415, 422, 501}


def _host_is_private(host: str) -> bool:
    """只允许 loopback/私有地址；域名先解析再判断，解析不了就当公网拒绝。"""

    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        return True
    try:
        address = ipaddress.ip_address(socket.gethostbyname(host))
    except (OSError, ValueError):
        return False
    return address.is_private or address.is_loopback


_PROXY_ENV = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
)


@contextlib.contextmanager
def _direct_http():
    """探测必须直连目标实例：临时摘掉 shell 里的代理变量，结束即恢复。

    本机 shell 可能带 ALL_PROXY=socks://…，httpx 不支持 socks 时连客户端都建不起来。
    """

    saved = {name: os.environ.pop(name) for name in _PROXY_ENV if name in os.environ}
    try:
        yield
    finally:
        os.environ.update(saved)


def _result(
    *,
    status: str,
    reachable: bool | None,
    supported: bool | None,
    http_status: int | None,
    error_code: str | None,
    reason: str | None = None,
    observed: dict | None = None,
) -> dict[str, Any]:
    """构造 artifact；``capability`` 由 status/supported 唯一决定，不手填。"""

    capability: str | None = None
    if status == "probed":
        if supported is True:
            capability = "supported"
        elif supported is False:
            capability = "unsupported"
        else:
            capability = "unverified"
    payload: dict[str, Any] = {
        "status": status,
        "capability": capability,
        "reachable": reachable,
        "supported": supported,
        "http_status": http_status,
        "error_code": error_code,
        "observed": observed
        or {"image_mimes": None, "document_mimes": None, "max_bytes": None},
    }
    if reason is not None:
        payload["reason"] = reason
    return payload


def _write(payload: dict[str, Any], output_dir: Path, *, label: str) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = output_dir / f"{label}-{stamp}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return path


def _base_url(args: argparse.Namespace) -> str | None:
    if args.base_url:
        return args.base_url
    return Settings().evolution_base_url or None


def _api_key(args: argparse.Namespace) -> str | None:
    if args.api_key:
        return args.api_key
    return Settings().evolution_api_key or None


def _reject_non_private(base_url: str) -> str | None:
    """返回被拒绝的 host；允许时返回 None。"""

    host = urlsplit(base_url).hostname or ""
    if not host:
        return "<missing>"
    if _host_is_private(host):
        return None
    return host


def _preflight_connection(
    base_url: str,
    api_key: str,
    connection: str,
    timeout: float,
) -> tuple[str, str | None]:
    """只读预检：实例存在且连接是 open，才允许真发。

    返回 ``(verdict, detail)``；verdict ∈ {"open", "not_found", "not_open",
    "unreachable"}。Evolution 对不存在的实例回 404 "instance does not exist"，
    对未连接实例回 state=close——两者都不是能力否定，必须挡在发送之前。
    """

    url = f"{base_url.rstrip('/')}/instance/connectionState/{connection}"
    try:
        with _direct_http():
            response = httpx.get(
                url,
                headers={"apikey": api_key},
                timeout=timeout,
                trust_env=False,
            )
    except (httpx.TimeoutException, httpx.TransportError) as exc:
        return "unreachable", type(exc).__name__
    except Exception as exc:  # 客户端初始化错误（如 socks 代理）也不能崩
        return "unreachable", f"{type(exc).__name__}: {exc}"
    if response.status_code == 404:
        return "not_found", response.text[:200]
    if response.status_code != 200:
        return "unreachable", f"HTTP {response.status_code}: {response.text[:200]}"
    try:
        state = response.json().get("instance", {}).get("state")
    except ValueError:
        return "unreachable", f"non-JSON: {response.text[:200]}"
    if state != "open":
        return "not_open", str(state)
    return "open", None



def _probe(args: argparse.Namespace) -> dict[str, Any]:
    path = Path(args.file)
    if not path.is_file():
        return _result(
            status="error",
            reachable=False,
            supported=None,
            http_status=None,
            error_code="probe_file_missing",
            reason=f"文件不存在：{path}",
        )
    content = path.read_bytes()
    if not content:
        return _result(
            status="error",
            reachable=False,
            supported=None,
            http_status=None,
            error_code="probe_file_empty",
            reason=f"文件为空：{path}",
        )
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    media_type = "image" if mime.startswith("image/") else "document"
    base_url = _base_url(args)
    api_key = _api_key(args)
    if not base_url or not api_key:
        return _result(
            status="not_run",
            reachable=None,
            supported=None,
            http_status=None,
            error_code="provider_not_configured",
            reason="未配置 EVOLUTION_BASE_URL / EVOLUTION_API_KEY",
        )
    refused_host = None if args.allow_any_host else _reject_non_private(base_url)
    if refused_host is not None:
        return _result(
            status="refused",
            reachable=None,
            supported=None,
            http_status=None,
            error_code="probe_host_not_private",
            reason=(
                f"拒绝向非私有主机探测：{refused_host}；"
                "确为测试实例请加 --allow-any-host"
            ),
        )
    verdict, detail = _preflight_connection(
        base_url, api_key, args.connection, args.timeout
    )
    if verdict == "not_found":
        return _result(
            status="error",
            reachable=True,
            supported=None,
            http_status=404,
            error_code="probe_instance_not_found",
            reason=f"实例不存在（404 不是能力否定）：{detail}",
        )
    if verdict == "not_open":
        return _result(
            status="error",
            reachable=True,
            supported=None,
            http_status=None,
            error_code="probe_instance_not_open",
            reason=(
                f"实例存在但连接状态为 {detail}，无法验证媒体能力；"
                "state=close 不等于 unsupported"
            ),
        )
    if verdict == "unreachable":
        return _result(
            status="probed",
            reachable=False,
            supported=None,
            http_status=None,
            error_code="probe_preflight_unreachable",
            reason=f"连接状态预检失败，按 unverified 处理：{detail}",
        )
    adapter = EvolutionAdapter(
        base_url=base_url,
        api_key=api_key,
        timeout_seconds=args.timeout,
    )
    media = ProviderMediaSend(
        content=content,
        filename=path.name,
        mime=mime,
        media_type=media_type,
        caption=args.caption,
    )
    try:
        with _direct_http():
            result = adapter.send_media(args.connection, args.recipient, media)
    except ProviderError as exc:
        code = exc.http_status
        capability_rejection = bool(code and code in _UNSUPPORTED_STATUS)
        return _result(
            status="probed",
            reachable=True,
            supported=False if capability_rejection else None,
            http_status=exc.http_status,
            error_code=exc.code,
            reason=None if capability_rejection else "认证/瞬时/模糊失败，按 unverified 处理",
        )
    except (httpx.TimeoutException, httpx.TransportError) as exc:
        return _result(
            status="probed",
            reachable=False,
            supported=None,
            http_status=None,
            error_code=type(exc).__name__,
            reason="网络/超时，按 unverified 处理",
        )
    observed = {
        "image_mimes": [mime] if media_type == "image" else [],
        "document_mimes": [mime] if media_type == "document" else [],
        "max_bytes": len(content),
    }
    if not result.external_message_id:
        return _result(
            status="probed",
            reachable=True,
            supported=None,
            http_status=200,
            error_code="probe_missing_external_id",
            reason="provider 返回成功但没有外部消息 id，按 unverified 处理",
            observed=observed,
        )
    return _result(
        status="probed",
        reachable=True,
        supported=True,
        http_status=200,
        error_code=None,
        observed=observed,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--connection", help="Evolution instance external id")
    parser.add_argument("--recipient", help="探测用测试号码")
    parser.add_argument("--file", help="小型图片/文档路径")
    parser.add_argument("--caption", default="T04-C capability probe")
    parser.add_argument(
        "--not-run",
        metavar="REASON",
        help="没有 t03 窗口时记录原因，不做任何网络调用",
    )
    parser.add_argument(
        "--confirm-live-send",
        action="store_true",
        help="真正发送测试媒体；缺省 dry，不建连接、不发请求",
    )
    parser.add_argument(
        "--allow-any-host",
        action="store_true",
        help="允许非私有主机（确为测试实例时才加）",
    )
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument(
        "--output-dir",
        default=str(Path(__file__).resolve().parents[2] / "evidence" / "t04c-probe"),
    )
    args = parser.parse_args(argv)

    output_dir = Path(args.output_dir)
    if args.not_run:
        payload = _result(
            status="not_run",
            reachable=None,
            supported=None,
            http_status=None,
            error_code="not_run",
            reason=args.not_run,
        )
        path = _write(payload, output_dir, label="not_run")
        print(json.dumps({**payload, "artifact": str(path)}, ensure_ascii=False))
        return 0
    if not (args.connection and args.recipient and args.file):
        parser.error("探测需要 --connection/--recipient/--file；无窗口请用 --not-run")
    if not args.confirm_live_send:
        payload = _result(
            status="dry_run",
            reachable=None,
            supported=None,
            http_status=None,
            error_code="confirm_live_send_required",
            reason="缺 --confirm-live-send：默认 dry，未发任何请求",
        )
        path = _write(payload, output_dir, label="dry_run")
        print(json.dumps({**payload, "artifact": str(path)}, ensure_ascii=False))
        return 0
    payload = _probe(args)
    path = _write(payload, output_dir, label="probe")
    print(json.dumps({**payload, "artifact": str(path)}, ensure_ascii=False))
    if payload["status"] == "error":
        return 1
    if payload["status"] == "refused":
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
