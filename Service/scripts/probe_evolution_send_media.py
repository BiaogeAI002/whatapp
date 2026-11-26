"""T04-C：Evolution v2.3.7 真实 ``sendMedia`` 能力探测。

只在 t03（Evolution 窗口）内运行；没有窗口时用 ``--not-run`` 记录原因，
不填 supported/unsupported、不伪造观测值。

用法：
    TMPDIR=/var/tmp uv run python scripts/probe_evolution_send_media.py \
        --connection <external_id> --recipient <test-number> --file <small.png>

    # 无 t03 窗口：
    TMPDIR=/var/tmp uv run python scripts/probe_evolution_send_media.py \
        --not-run "t03 窗口未开放"

判定（写入 ``evidence/t04c-probe/`` 的 JSON）：
- 明确成功 → ``supported=true``，``observed`` 只记本次真实测到的文件；
- 明确 4xx（非 408）/feature-not-available → ``supported=false``；
- 超时 / 5xx / 网络不可达 / 结果模糊 → ``supported=null``（=``unverified``，
  **不得**填 ``false``），交由能力值人工确认。
"""

import argparse
import json
import mimetypes
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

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


def _result(
    *,
    status: str,
    reachable: bool | None,
    supported: bool | None,
    http_status: int | None,
    error_code: str | None,
    reason: str | None = None,
    observed: dict | None = None,
) -> dict:
    payload = {
        "status": status,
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


def _write(payload: dict, output_dir: Path, *, label: str) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = output_dir / f"{label}-{stamp}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return path


def _probe(args: argparse.Namespace) -> dict:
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
    settings = Settings()
    if not settings.evolution_base_url or not settings.evolution_api_key:
        return _result(
            status="not_run",
            reachable=None,
            supported=None,
            http_status=None,
            error_code="provider_not_configured",
            reason="未配置 EVOLUTION_BASE_URL / EVOLUTION_API_KEY",
        )
    adapter = EvolutionAdapter(
        base_url=settings.evolution_base_url,
        api_key=settings.evolution_api_key,
    )
    media = ProviderMediaSend(
        content=content,
        filename=path.name,
        mime=mime,
        media_type=media_type,
        caption=args.caption,
    )
    try:
        result = adapter.send_media(args.connection, args.recipient, media)
    except ProviderError as exc:
        code = exc.http_status
        definite_rejection = bool(code and 400 <= code < 500 and code != 408)
        return _result(
            status="probed",
            reachable=True,
            supported=False if definite_rejection else None,
            http_status=exc.http_status,
            error_code=exc.code,
            reason=None if definite_rejection else "模糊失败，按 unverified 处理",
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
    payload = _probe(args)
    path = _write(payload, output_dir, label="probe")
    print(json.dumps({**payload, "artifact": str(path)}, ensure_ascii=False))
    return 0 if payload["status"] != "error" else 1


if __name__ == "__main__":
    sys.exit(main())
