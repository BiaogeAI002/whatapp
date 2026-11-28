#!/usr/bin/env python3
"""前端路由与页面清单：从代码生成，不手工维护。

为什么有这个脚本
    文档里曾有「页面清单」，但散在 FRONTEND-INTEGRATION-MAP 的 11 个专项小节与
    FRONTEND-API-INTEGRATION-MATRIX 的「页面」列里，粒度不一致，也没有一份按路由列出；
    于是「文档说某某页面存在 / 代码里没有」这类差异没有任何单一权威可对。
    这里把权威定死在代码上：路由看 `vue/admin/src/app/router/index.ts`，
    页面看 `vue/admin/src/features/workspace/catalog.ts`。文档只指向本脚本。

用法
    TMPDIR=/var/tmp python3 scripts/frontend_route_inventory.py            # Markdown 表到 stdout
    TMPDIR=/var/tmp python3 scripts/frontend_route_inventory.py --format json
    python3 scripts/frontend_route_inventory.py --repo /path/to/repo --commit <sha>

退出码
    0  正常输出
    2  无法运行（缺文件或结构改变到无法解析）——此时不会输出半截表

结构依赖（改代码时注意）
    1. router 里的字面路由写成 `{ path: '/x', name: 'x', ... }` 单行对象；
       布局根写成单独一行 `path: '/',`（无 name），本脚本按这一行识别；
    2. 子路由来自 `...pages.map(...)`，因此 workspace 页一律等于 catalog 的 `page.id`；
    3. catalog 每个页面是一行 `page('id', '标题', '分组', 'Fxx', ...)`；
    4. 平台专属 = 末参 `{ platform: true }`；条件启用 = `{ conditional: true, reason: '...' }`。
    以上任一条被改成跨行或换成别的写法，本脚本应报错退出 2 而不是静默少行。
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROUTER_REL = "vue/admin/src/app/router/index.ts"
CATALOG_REL = "vue/admin/src/features/workspace/catalog.ts"

# { path: '/login', name: 'login', ... }  —— 只认单行字面量
ROUTE_RE = re.compile(r"\{\s*path:\s*'([^']+)'\s*,\s*name:\s*'([^']+)'")
CATCH_ALL_RE = re.compile(r"path:\s*'/:pathMatch")
ROOT_RE = re.compile(r"^\s*path:\s*'/\s*'\s*,?\s*$")
# 行首 page('id', '标题', '分组', 'Fxx', ...
PAGE_RE = re.compile(
    r"^\s*page\(\s*'([^']+)'\s*,\s*'([^']*)'\s*,\s*'([^']*)'\s*,\s*'([^']*)'"
)


def fail(msg: str) -> int:
    print(f"FRONTEND_ROUTE_INVENTORY: {msg}", file=sys.stderr)
    return 2


def run_git(repo: Path, *args: str) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.strip()


def parse_router(path: Path) -> tuple[list[dict], list[dict], int, list[dict]]:
    """返回 (字面路由, catch-all 列表, 是否有 pages.map, 布局根列表)。"""
    lines = path.read_text(encoding="utf-8").splitlines()
    literal: list[dict] = []
    catch_all: list[dict] = []
    roots: list[dict] = []
    has_children_from_pages = False
    for lineno, line in enumerate(lines, start=1):
        if CATCH_ALL_RE.search(line):
            catch_all.append({"path": "/:pathMatch(.*)*", "line": lineno})
            continue
        if "...pages.map(" in line:
            has_children_from_pages = True
            continue
        if ROOT_RE.match(line):
            roots.append({"path": "/", "line": lineno})
            continue
        m = ROUTE_RE.search(line)
        if m:
            literal.append({"path": m.group(1), "name": m.group(2), "line": lineno})
    return literal, catch_all, has_children_from_pages, roots


def parse_catalog(path: Path) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    pages: list[dict] = []
    for lineno, line in enumerate(lines, start=1):
        m = PAGE_RE.match(line)
        if not m:
            continue
        page_id, title, group, feature = m.group(1), m.group(2), m.group(3), m.group(4)
        platform = "platform: true" in line
        conditional = "conditional: true" in line
        reason = None
        if conditional:
            rm = re.search(r"reason:\s*'([^']*)'", line)
            reason = rm.group(1) if rm else ""
        pages.append(
            {
                "id": page_id,
                "title": title,
                "group": group,
                "feature": feature,
                "platform_only": platform,
                "conditional": conditional,
                "reason": reason,
                "line": lineno,
            }
        )
    return pages


def build(repo: Path) -> dict:
    router_path = repo / ROUTER_REL
    catalog_path = repo / CATALOG_REL
    if not router_path.is_file():
        raise FileNotFoundError(str(router_path))
    if not catalog_path.is_file():
        raise FileNotFoundError(str(catalog_path))

    literal, catch_all, from_pages, roots = parse_router(router_path)
    pages = parse_catalog(catalog_path)
    if not pages:
        raise ValueError("catalog 解析到 0 个页面（结构可能已变）")
    if not from_pages:
        raise ValueError("router 里没有 ...pages.map(...)，workspace 页来源不明")
    if not literal:
        raise ValueError("router 里没有解析到任何字面路由")
    if not roots:
        raise ValueError("router 里没有解析到布局根 `path: '/',`")

    routes: list[dict] = []
    for item in roots:
        routes.append(
            {
                "path": "/",
                "page_id": "",
                "title": "（布局根；子路由 = 下方 workspace 页）",
                "group": "",
                "feature": "",
                "kind": "layout",
                "platform_only": False,
                "conditional": False,
                "reason": None,
                "source": f"{ROUTER_REL}:{item['line']}",
            }
        )
    for item in literal:
        routes.append(
            {
                "path": item["path"],
                "page_id": item["name"],
                "title": "",
                "group": "",
                "feature": "",
                "kind": "auth",
                "platform_only": False,
                "conditional": False,
                "reason": None,
                "source": f"{ROUTER_REL}:{item['line']}",
            }
        )
    for page in pages:
        routes.append(
            {
                "path": f"/{page['id']}",
                "page_id": page["id"],
                "title": page["title"],
                "group": page["group"],
                "feature": page["feature"],
                "kind": "workspace",
                "platform_only": page["platform_only"],
                "conditional": page["conditional"],
                "reason": page["reason"],
                "source": f"{CATALOG_REL}:{page['line']}",
            }
        )
    for item in catch_all:
        routes.append(
            {
                "path": "/:pathMatch(.*)*",
                "page_id": "",
                "title": "404 兜底",
                "group": "",
                "feature": "",
                "kind": "fallback",
                "platform_only": False,
                "conditional": False,
                "reason": None,
                "source": f"{ROUTER_REL}:{item['line']}",
            }
        )

    return {
        "generated_by": "scripts/frontend_route_inventory.py",
        "routes_from": [ROUTER_REL, CATALOG_REL],
        "counts": {
            "total": len(routes),
            "auth": sum(1 for r in routes if r["kind"] == "auth"),
            "layout_root": sum(1 for r in routes if r["kind"] == "layout"),
            "workspace": sum(1 for r in routes if r["kind"] == "workspace"),
            "fallback": sum(1 for r in routes if r["kind"] == "fallback"),
            "platform_only": sum(1 for r in routes if r["platform_only"]),
            "conditional": sum(1 for r in routes if r["conditional"]),
        },
        "routes": routes,
    }


def render_md(data: dict, commit: str | None, command: str) -> str:
    c = data["counts"]
    head = [
        "<!-- 本表由脚本生成，不要手工编辑 -->",
        f"<!-- generated_by: {data['generated_by']} -->",
        f"<!-- commit: {commit or 'unknown'} -->",
        f"<!-- command: {command} -->",
        "",
        f"合计 **{c['total']}** 条：认证 {c['auth']} · 布局根 {c['layout_root']} · "
        f"workspace {c['workspace']} · 兜底 {c['fallback']}；"
        f"其中平台专属 {c['platform_only']} 条、条件启用 {c['conditional']} 条。",
        "",
        "| 路径 | 页面名 | page.id | 分组 | 能力 | 类型 | 平台专属 | 条件 | 来源 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    rows = []
    for r in data["routes"]:
        cond = "是" if r["conditional"] else "—"
        if r["conditional"] and r["reason"]:
            cond = f"是（{r['reason']}）"
        rows.append(
            "| `{}` | {} | {} | {} | {} | {} | {} | {} | `{}` |".format(
                r["path"],
                r["title"] or "—",
                r["page_id"] or "—",
                r["group"] or "—",
                r["feature"] or "—",
                r["kind"],
                "是" if r["platform_only"] else "—",
                cond,
                r["source"],
            )
        )
    return "\n".join(head + rows) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="从代码生成前端路由与页面清单")
    ap.add_argument("--repo", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--commit", default=None, help="绑定提交（默认取 git rev-parse HEAD）")
    ap.add_argument("--format", choices=["md", "json"], default="md")
    args = ap.parse_args(argv)

    repo = Path(args.repo).resolve()
    try:
        data = build(repo)
    except FileNotFoundError as exc:
        return fail(f"缺少输入文件：{exc}")
    except (ValueError, OSError) as exc:
        return fail(f"解析失败：{exc}")

    commit = args.commit or run_git(repo, "rev-parse", "HEAD")
    if args.format == "json":
        payload = dict(data, commit=commit)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    command = "TMPDIR=/var/tmp python3 scripts/frontend_route_inventory.py"
    print(render_md(data, commit, command), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
