#!/usr/bin/env bash
# 门禁环境前置检查（check-fast 的第一道）
#
# 为什么需要这道检查：Makefile 的 recipe 里写的是 `uv run …` / `pnpm -r …`，而这两个工具
# 都不在默认 PATH 里（uv 在 ~/.local/bin，pnpm 在 ~/.local/share/pnpm）。缺工具时 shell 以
# 127 退出，回执里只看得到「门禁失败」，与真正的代码红无法区分——2026-11-28 06:30 因此
# 误读过一次。本脚本把这类失败单独标成环境问题：
#
#   EXIT=0  工具齐，门禁可以继续跑
#   EXIT=2  环境缺工具，门禁未运行（NOT_RUN，不是代码失败）
#
# 与 scripts/gate_tests.sh 的退出码语义一致：0 通过 / 2 无法运行。
set -u

missing=0

require() {
  name="$1"
  hint="$2"
  if command -v "$name" >/dev/null 2>&1; then
    return 0
  fi
  echo "ENV: $name 不在 PATH（$hint）" >&2
  missing=$((missing + 1))
}

require uv '应在 $HOME/.local/bin/uv；export PATH="$HOME/.local/bin:$PATH"'
require pnpm '应在 $HOME/.local/share/pnpm/pnpm；export PATH="$HOME/.local/share/pnpm:$PATH"'

if [ "$missing" -gt 0 ]; then
  echo "ENV: 缺 $missing 项工具，check-fast 未运行（EXIT=2：环境问题，不是代码红）" >&2
  exit 2
fi

echo "ENV: uv=$(command -v uv) pnpm=$(command -v pnpm)"
exit 0
