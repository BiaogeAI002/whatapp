#!/usr/bin/env bash
# 门禁环境前置检查（check / check-fast / check-db 的第一道）
#
# 为什么需要：Makefile 的 recipe 里写的是 `uv run …` / `pnpm -r …`，而这两个工具都不在
# 默认 PATH 里（uv 在 ~/.local/bin，pnpm 在 ~/.local/share/pnpm）。缺工具时 shell 以 127
# 退出，回执里只看得到「门禁失败」，与真正的代码红无法区分——2026-11-28 06:30 因此误读过一次。
#
# 两种失败都要单独说清，因为它们属于两个不同的退出族：
#   ① 名字在 PATH 里根本找不到               → 真跑会 127
#   ② 名字找得到，但不是可执行文件（644）    → 真跑会 126
# ② 是 2026-11-28 测试QA 实测出来的假绿：bash 的 `command -v` 对「存在但不可执行」的普通
# 文件仍返回 0，只看它就会守解放行、真跑 126。所以这里必须再判 -f 且 -x。
#
# EXIT=0  工具齐且可执行，门禁可以继续跑
# EXIT=2  环境问题（缺工具 / 不可执行），门禁未运行（NOT_RUN，不是代码失败）
#
# 与 scripts/gate_tests.sh 的退出码语义一致：0 通过 / 2 无法运行。
set -u

missing=0

require() {
  name="$1"
  hint="$2"
  path=$(command -v "$name" 2>/dev/null || true)

  if [ -z "$path" ]; then
    echo "ENV: $name 不在 PATH（$hint）" >&2
    missing=$((missing + 1))
    return 0
  fi

  if [ ! -f "$path" ] || [ ! -x "$path" ]; then
    echo "ENV: $name 在 PATH 但不是可执行文件：$path（chmod +x，或修 PATH 顺序）" >&2
    missing=$((missing + 1))
    return 0
  fi

  return 0
}

require uv '应在 $HOME/.local/bin/uv；export PATH="$HOME/.local/bin:$PATH"'
require pnpm '应在 $HOME/.local/share/pnpm/pnpm；export PATH="$HOME/.local/share/pnpm:$PATH"'

if [ "$missing" -gt 0 ]; then
  echo "ENV: 缺 $missing 项工具，门禁未运行（EXIT=2：环境问题，不是代码红）" >&2
  exit 2
fi

echo "ENV: uv=$(command -v uv) pnpm=$(command -v pnpm)"
exit 0
