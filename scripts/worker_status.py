#!/usr/bin/env python3
"""Worker 状态门禁：逐个 worker 跑 `--status`，汇总成一行结论。

契约（BE 在 `Service/app/workers/status.py` 实现）：
- 一行 JSON 到 stdout，字段 `worker/db_ok/pending/oldest_pending_seconds/
  expired_leases/version`；
- 退出码 0 健康 / 1 降级（最老 pending > 60s 或存在过期租约）/ 2 DB 不可达。
  刚入队的 pending 仍算健康，降级只看积压时长和过期租约。

本脚本的判定（供 `make worker-status` 使用）：
- 源码里没有 `--status` 的模块打印「未接入」，不计失败。先做静态判断而不是直接
  跑，是为了避免误跑还没接 CLI 的模块让它空转一个循环；
- exit 0 但 stdout 没有合法 JSON：不合格（旧 campaign worker 就是 import 完
  exit 0 的假绿，这条必须挡住）；
- exit 0 但 JSON 里 db_ok=false：不合格（自相矛盾）；
- exit 1 = 降级、exit 2 = DB 不可达、超时或其他非 0 = 失败；
- 任一降级或失败，本脚本以 1 退出；全部 ok / 未接入则 0。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SERVICE_DIR = REPO_ROOT / "Service"
WORKERS_DIR = SERVICE_DIR / "app" / "workers"
NON_WORKER_MODULES = {"__init__", "status"}
REQUIRED_KEYS = (
    "worker",
    "db_ok",
    "pending",
    "oldest_pending_seconds",
    "expired_leases",
    "version",
)
OK = "ok"
DEGRADED = "降级"
FAILED = "失败"
NOT_WIRED = "未接入"


def worker_modules() -> list[str]:
    return sorted(
        path.stem for path in WORKERS_DIR.glob("*.py") if path.stem not in NON_WORKER_MODULES
    )


def declares_status(module: str) -> bool:
    source = (WORKERS_DIR / f"{module}.py").read_text(encoding="utf-8", errors="replace")
    return "--status" in source


def last_json_object(stdout: str) -> dict | None:
    for line in reversed([line.strip() for line in stdout.splitlines() if line.strip()]):
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def _summary_fields(status: dict) -> str:
    return (
        f"pending={status.get('pending')}, "
        f"oldest_pending_seconds={status.get('oldest_pending_seconds')}, "
        f"expired_leases={status.get('expired_leases')}"
    )


def _judge(status: dict, returncode: int) -> tuple[str, str]:
    missing = [key for key in REQUIRED_KEYS if key not in status]
    if missing:
        return FAILED, f"状态 JSON 缺字段 {','.join(missing)}"
    if returncode == 0:
        if status.get("db_ok") is not True:
            return FAILED, "exit 0 但 db_ok 不是 true，自相矛盾"
        return OK, _summary_fields(status)
    if returncode == 1:
        return DEGRADED, _summary_fields(status)
    if returncode == 2:
        return FAILED, "DB 不可达（exit 2）"
    return FAILED, f"意外退出码 {returncode}"


def probe(module: str, python: Path, timeout: float) -> tuple[str, str]:
    command = [str(python), "-m", f"app.workers.{module}", "--status"]
    try:
        completed = subprocess.run(
            command,
            cwd=str(SERVICE_DIR),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=os.environ.copy(),
        )
    except subprocess.TimeoutExpired:
        return FAILED, f"--status 超过 {timeout:g}s 未返回"
    if completed.returncode == 0 and not completed.stdout.strip():
        return FAILED, "exit 0 但没有输出，疑似 import 完就退出"
    status = last_json_object(completed.stdout)
    if status is None:
        tail = completed.stderr.strip().splitlines()[-1:] or ["（无输出）"]
        return FAILED, f"exit {completed.returncode}，未输出合法状态 JSON；stderr: {tail[0][:160]}"
    return _judge(status, completed.returncode)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run every worker's --status probe")
    parser.add_argument(
        "--python",
        default=str(SERVICE_DIR / ".venv" / "bin" / "python"),
        help="解释器（默认 Service/.venv/bin/python，与 worker 运行时一致）",
    )
    parser.add_argument("--timeout", type=float, default=20.0, help="单个 worker 超时秒数")
    args = parser.parse_args(argv)

    python = Path(args.python)
    if not python.exists():
        print(f"错误：解释器不存在 {python}（用 --python 指定）", file=sys.stderr)
        return 2
    if not WORKERS_DIR.is_dir():
        print(f"错误：worker 目录不存在 {WORKERS_DIR}", file=sys.stderr)
        return 2

    counts = {OK: 0, DEGRADED: 0, FAILED: 0, NOT_WIRED: 0}
    for module in worker_modules():
        if not declares_status(module):
            counts[NOT_WIRED] += 1
            print(f"{module}: {NOT_WIRED}（源码无 --status 入口）")
            continue
        label, detail = probe(module, python, args.timeout)
        counts[label] += 1
        print(f"{module}: {label}（{detail}）")

    print(
        f"汇总: {counts[OK]} ok, {counts[DEGRADED]} 降级, "
        f"{counts[FAILED]} 失败, {counts[NOT_WIRED]} 未接入"
    )
    return 1 if counts[DEGRADED] or counts[FAILED] else 0


if __name__ == "__main__":
    raise SystemExit(main())
