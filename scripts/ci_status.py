#!/usr/bin/env python3
"""查询 GitHub Actions 最新运行结果，供 Claude/Codex 在本地核实 CI 验收记录。

用法：
  python3 scripts/ci_status.py                     # main 分支最近 5 次 run
  python3 scripts/ci_status.py --branch feat/x     # 指定分支
  python3 scripts/ci_status.py --wait              # 轮询等待最新 run 结束再判定

鉴权（仓库为私有，匿名 404；二选一）：
  1. 环境变量 GITHUB_TOKEN —— 细粒度 PAT，只需本仓库 Actions 只读权限
  2. 本机 gh CLI 已 `gh auth login` —— 脚本自动执行 `gh auth token` 取凭据

退出码：0 最新 run success；1 最新 run failure/cancelled；2 无法查询（网络/鉴权/限流）。
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

REPO = os.environ.get("WA_REPO", "BiaogeAI002/whatapp")
API = f"https://api.github.com/repos/{REPO}/actions/runs"


def _token() -> str | None:
    # 私有仓库必须带凭据；gh CLI 登录过就复用它的 token，避免再管一份密钥
    if os.environ.get("GITHUB_TOKEN"):
        return os.environ["GITHUB_TOKEN"]
    try:
        out = subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, timeout=10
        )
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def _fetch(branch: str) -> list[dict]:
    query = urllib.parse.urlencode({"branch": branch, "per_page": 5})
    req = urllib.request.Request(
        f"{API}?{query}", headers={"Accept": "application/vnd.github+json"}
    )
    tok = _token()
    if tok:
        req.add_header("Authorization", f"Bearer {tok}")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp).get("workflow_runs", [])
    except urllib.error.HTTPError as e:
        hint = "鉴权失败/无权限" if e.code in (401, 403) else "仓库不存在或不可见"
        print(f"查询失败 HTTP {e.code}（{hint}）。私有仓库需 GITHUB_TOKEN 或 gh auth login。", file=sys.stderr)
        sys.exit(2)
    except (urllib.error.URLError, TimeoutError) as e:
        print(f"网络错误：{e}", file=sys.stderr)
        sys.exit(2)


def _report(runs: list[dict]) -> int:
    if not runs:
        print(f"{REPO} 该分支没有 Actions 运行记录")
        return 2
    for r in runs:
        verdict = r["conclusion"] or r["status"]
        print(f"{r['head_sha'][:9]}  {verdict:<10}  {r['name']}  {r['created_at']}  {r['html_url']}")
    latest = runs[0]
    return 0 if latest["conclusion"] == "success" else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="查询 GitHub Actions CI 结果")
    ap.add_argument("--branch", default="main")
    ap.add_argument("--wait", action="store_true", help="等待最新 run 结束（每 30s 轮询，最长 40 分钟）")
    args = ap.parse_args()

    runs = _fetch(args.branch)
    if not args.wait:
        return _report(runs)

    deadline = time.monotonic() + 40 * 60
    while runs and runs[0]["status"] != "completed" and time.monotonic() < deadline:
        print(f"最新 run {runs[0]['head_sha'][:9]} 仍在 {runs[0]['status']}，30s 后重查…")
        time.sleep(30)
        runs = _fetch(args.branch)
    return _report(runs)


if __name__ == "__main__":
    sys.exit(main())
