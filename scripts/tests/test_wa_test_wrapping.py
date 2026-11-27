"""Makefile 前端测试段必须经并发闸门（§248 第 ⑥ 条）。

背景：`check`（:75）与 `check-fast`（:96）原来都是裸 `pnpm -r test`，6 个包的
`test` 脚本全是 `vitest run`，于是这条前端测试段完全在 `wa-test` 之外——可以和
别人正在跑的 gated vitest 并行，把 15G 内存推向 OOM（与 06:15 那次同源）。

本测试只盯结构，不执行 pnpm/vitest（`.venv` 与 node_modules 都不需要）：

① 两处 recipe 都必须是 `TMPDIR=/var/tmp WA_TEST_TYPE=vitest $(WA_TEST) pnpm -r test`；
② 不许残留任何裸 `pnpm -r test` 行——漏包一处等于没包；
③ 必须显式 `WA_TEST_TYPE=vitest`，不许靠「判不出类型 → 两把锁」去拿全局独占
   （那会把 pytest 线也堵住，与群规⑥ 的「同类同时一份」相悖）；
④ `export WA_TEST ?=` 必须仍在：没有 export，recipe 里 `$(WA_TEST)` 会展开成空串，
   变成「没设就不检查」的静默裸跑。

运行：`python3 -m unittest discover -s scripts/tests -p 'test_*.py'`（check-fast 已含）。
"""

import unittest
from pathlib import Path

MAKEFILE = Path(__file__).resolve().parents[2] / "Makefile"

WRAPPED = "TMPDIR=/var/tmp WA_TEST_TYPE=vitest $(WA_TEST) pnpm -r test"
BARE = "pnpm -r test"


class WaTestWrappingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = MAKEFILE.read_text(encoding="utf-8")
        self.lines = self.text.splitlines()

    def test_both_recipes_are_wrapped(self) -> None:
        self.assertEqual(
            self.text.count(WRAPPED),
            2,
            "check 与 check-fast 两处都必须包成同一条闸门命令",
        )

    def test_no_bare_pnpm_test_left(self) -> None:
        bare = [line for line in self.lines if line.strip() == BARE]
        self.assertEqual(bare, [], "仍有未包 wa-test 的裸 `pnpm -r test`")

    def test_vitest_type_is_explicit(self) -> None:
        wrapped = [line for line in self.lines if WRAPPED in line]
        self.assertEqual(len(wrapped), 2)
        for line in wrapped:
            self.assertIn("WA_TEST_TYPE=vitest", line)
            # 不许退化成 `$(WA_TEST) pnpm -r test`（argv 无 vitest → 新版会拿两把锁）
            self.assertNotIn(
                "WA_TEST_TYPE=both",
                line,
                "不许靠全局独占解决前端锁问题",
            )

    def test_wa_test_variable_is_exported(self) -> None:
        self.assertIn(
            "export WA_TEST ?=",
            self.text,
            "缺 export 时 $(WA_TEST) 在 recipe 里是空串，会静默裸跑",
        )


if __name__ == "__main__":
    unittest.main()
