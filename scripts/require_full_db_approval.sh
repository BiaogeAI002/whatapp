#!/usr/bin/env bash
# check-db 的显式放行闸：本机默认拒绝运行全量 MySQL 套件。
#
# 依据：用户 2026-11-25 规则——本机不跑全量 MySQL 套件 / `make check-db` / gate full，
# 「谁启动就停谁」；本机证据只认 check-fast、定向契约测试（tests/integration/contracts）、
# docs-check、verify-only，全量与远端 CI 一律记 not_run。
# 2026-11-28 06:15 曾误起一次全量（单元 ops-mcheck-9d4f，06:22 停在 pytest 5%），
# 所以这一道不靠"记得别跑"，靠入口直接拒绝。
#
# 为什么改本地入口、不改 CI：远端 CI 是这条全量流程唯一合法的执行地（GitHub Actions 自带
# MySQL 服务），不动它；本机入口才是「工具齐、手一滑就跑起来」的那一处，闸必须装在这里。
#
# EXIT=0  ALLOW_FULL_DB=1，显式放行，check-db 继续
# EXIT=2  未显式放行，拒绝（NOT_RUN：策略禁跑，不是测试失败）
# EXIT=2  已放行但并发闸门 WA_TEST 缺失/不可执行：拒绝继续——绝不静默裸跑
set -u

allow="${ALLOW_FULL_DB:-0}"

if [ "$allow" != "1" ]; then
  echo "REFUSED: 按用户规则本机禁跑全量 MySQL 套件（make check-db / gate full）；远端 CI 才跑。" >&2
  echo "REFUSED: 用户 2026-11-25 明令「谁启动就停谁」（2026-11-28 06:15 已有一次误起）。" >&2
  echo "REFUSED: 确需本机运行必须显式 ALLOW_FULL_DB=1 并在回执写明理由；否则只跑被允许的替代：" >&2
  echo "REFUSED:   make check-fast / pytest tests/integration/contracts / make docs-check / verify-only。" >&2
  exit 2
fi

# 放行之后仍必须拿得到并发闸门：不经 wa-test 的全量 pytest 在并发锁看来不存在，
# 会与别人正在跑的 gated 跑并行（正是 06:15 两个 pytest 同时压 MySQL 的条件）。
wa_test="${WA_TEST:-}"
if [ ! -x "$wa_test" ]; then
  echo "ENV: WA_TEST 未设置或不可执行（当前值：「${wa_test}」）。" >&2
  echo "ENV: 拒绝继续——不能拿没有并发闸门的裸 pytest 跑全量，那样等于绕开同类单份的锁。" >&2
  echo "ENV: 修法：把 WA_TEST 指向并发闸门脚本的绝对路径（Makefile 顶部已 export WA_TEST ?= …）。" >&2
  exit 2
fi

echo "DB_GATE: ALLOW_FULL_DB=1 已显式放行；回执里必须写明为什么需要本机全量、以及谁批准的。"
exit 0
