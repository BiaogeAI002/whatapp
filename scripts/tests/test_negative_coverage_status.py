"""fixture 级单测：负向覆盖扫描器的可达判据（scripts/check_negative_coverage_status.py）。

为什么这样测：
  * 整仓跑要 205 个 op、依赖真实 Service 树，慢且脆；这里在临时目录造最小
    `Service/{app,tests,contracts}` + `docs/quality/negative-coverage-qualified.json`，
    以该目录为 cwd 跑**真脚本**，断言 stdout 的六行与三栏。
  * 脚本**没有** `if __name__ == "__main__"` 守卫——import 即执行（模块级 open(LOCK)
    与 os.walk），所以只能当可执行程序跑，不能 import 后调函数。

四条判据（都是「判据被改坏就会红」的回归网）：
  ① 跨包调用：handler 调别的包的 service，再经同包 sibling 裸名调用才 raise 的码，
     必须计可达（v9 修的「递归切被调方 ctx」）
  ② 再导出 facade：模块只有 import 没有 def，也要跟到真正 raise 的包（v9/v10）
  ③ 三栏硬／qualified／excluded：直 raise → hard；只经 IntegrityError 兜底 helper →
     excluded；同一形态但入了 qualified 清单 → qualified（v11）
  ④ 同一输入两遍：stdout 逐字节相同（六行靠它可复现）

关于 RED 的预期（别照着「只红一条」去改）：
  把 `reachable()` 的 ctx 下传改坏（`target_module` → `dotted`）时，**预期 3 红**——
  ① 跨包解析、③ 三栏分栏、⑥ 兜底误标都会红。原因是 v11 起 `FALLBACK_HELPERS`
  也按模块 ctx 索引，这一处注入同时打在「跨包解析」与「兜底识别」两个耦合点上。
"""

import json
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

SCANNER = Path(__file__).resolve().parents[1] / "check_negative_coverage_status.py"
ROWS_HEADER = "status reachable covered gap"
BINS_HEADER = "status hard qualified excluded"


def _service_error(status: int, func: str = "do_work") -> str:
    return (
        f"def {func}():\n"
        f'    raise ServiceError("STATE_CONFLICT", "冲突", status_code={status})\n'
    )


def _fallback_helper(status: int = 409) -> str:
    """兜底包装：返回注解 ServiceError + 形参注解 IntegrityError。"""
    return textwrap.dedent(
        f'''
        from sqlalchemy.exc import IntegrityError

        from app.core.errors import ServiceError


        def _conflict(exc: IntegrityError) -> ServiceError:
            return ServiceError("STATE_CONFLICT", "冲突", status_code={status})
        '''
    )


def _handler_using_fallback(path: str) -> str:
    return textwrap.dedent(
        f'''
        from fastapi import APIRouter
        from sqlalchemy.exc import IntegrityError

        from app.modules.common import errors

        router = APIRouter()


        @router.post("{path}")
        def create_thing():
            try:
                return {{"ok": True}}
            except IntegrityError as exc:
                raise errors._conflict(exc) from exc
        '''
    )


class ScannerFixtureTest(unittest.TestCase):
    """最小 fixture：假 api.py + 假 service.py + 假契约 + 空 qualified 清单。"""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="scanner-fixture-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        # 扫描器扫 Service/tests 与 Service/app；两个目录都必须存在
        self.write("Service/app/__init__.py")
        self.write("Service/tests/__init__.py")
        # v11 起扫描器强制读 qualified 清单：缺文件即 exit 2（fail-closed）
        self.write(
            "docs/quality/negative-coverage-qualified.json",
            json.dumps({"version": 1, "entries": []}),
        )

    # ---- fixture 工具 ----

    def write(self, rel: str, text: str = "") -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def contract(self, paths: dict) -> None:
        self.write(
            "Service/contracts/openapi.lock.json",
            json.dumps({"openapi": "3.1.0", "paths": paths}),
        )

    def run_scanner(self) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCANNER)],
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=120,
        )

    def block_row(self, stdout: str, header: str, status: str) -> tuple[int, int, int]:
        lines = stdout.splitlines()
        self.assertIn(header, lines, f"输出里没有区块表头「{header}」：\n{stdout}")
        start = lines.index(header) + 1
        for line in lines[start:]:
            parts = line.split()
            if not parts or line.startswith("  ["):
                break
            if len(parts) == 4 and parts[0] == status:
                return tuple(int(part) for part in parts[1:])  # type: ignore[return-value]
        self.fail(f"「{header}」区块里没有 {status} 行：\n{stdout}")

    def row(self, stdout: str, status: str) -> tuple[int, int, int]:
        return self.block_row(stdout, ROWS_HEADER, status)

    def bins(self, stdout: str, status: str) -> tuple[int, int, int]:
        return self.block_row(stdout, BINS_HEADER, status)

    # ---- ① 跨包调用 ----

    def test_cross_package_raise_counts_as_reachable(self):
        """handler 跨包调 service，且 raise 在第二跳的同包 sibling 里。

        这一跳必须切到**被调方自己的模块上下文**才解析得到；ctx 下传被改坏
        （v8 的老 bug）时这一格会掉成 0。
        """
        self.contract({"/api/v1/alpha": {"post": {"responses": {"200": {}, "409": {}}}}})
        self.write("Service/app/modules/__init__.py")
        self.write("Service/app/modules/alpha/__init__.py")
        self.write(
            "Service/app/modules/alpha/api.py",
            textwrap.dedent(
                """
                from fastapi import APIRouter

                from app.modules.beta import service as beta_svc

                router = APIRouter()


                @router.post("/api/v1/alpha")
                def create_alpha():
                    return beta_svc.do_work()
                """
            ),
        )
        self.write("Service/app/modules/beta/__init__.py")
        self.write(
            "Service/app/modules/beta/service.py",
            "def do_work():\n    return _fail()\n",
        )
        self.write("Service/app/modules/beta/helpers.py", _service_error(409, func="_fail"))

        result = self.run_scanner()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.row(result.stdout, "409"), (1, 0, 1))

    # ---- ② 再导出 facade ----

    def test_reexport_facade_raise_counts_as_reachable(self):
        """只有 import、没有 def 的 facade 模块，要跟到真正 raise 的包。"""
        self.contract({"/api/v1/gamma": {"post": {"responses": {"200": {}, "409": {}}}}})
        self.write("Service/app/modules/__init__.py")
        self.write("Service/app/modules/gamma/__init__.py")
        self.write(
            "Service/app/modules/gamma/api.py",
            textwrap.dedent(
                """
                from fastapi import APIRouter

                from app.modules.gamma import facade

                router = APIRouter()


                @router.post("/api/v1/gamma")
                def create_gamma():
                    return facade.do_work()
                """
            ),
        )
        self.write(
            "Service/app/modules/gamma/facade.py",
            "from app.modules.delta.impl import do_work\n",
        )
        self.write("Service/app/modules/delta/__init__.py")
        self.write("Service/app/modules/delta/impl.py", _service_error(409))

        result = self.run_scanner()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.row(result.stdout, "409"), (1, 0, 1))

    # ---- ③ 三栏：hard / qualified / excluded ----

    def test_three_columns_split_fallback_from_hard(self):
        """直 raise → hard；只靠 IntegrityError 兜底 → excluded；入清单 → qualified。

        三个 op 的 409 声明相同，差别只在代码形态与 qualified 清单：
        有效分母（reachable 行）= hard + qualified = 2，excluded 不入门禁。
        """
        self.contract(
            {
                "/api/v1/alpha": {"post": {"responses": {"409": {}}}},
                "/api/v1/beta": {"post": {"responses": {"409": {}}}},
                "/api/v1/gamma": {"post": {"responses": {"409": {}}}},
            }
        )
        self.write("Service/app/modules/__init__.py")
        self.write("Service/app/modules/common/__init__.py")
        self.write("Service/app/modules/common/errors.py", _fallback_helper(409))

        # alpha：直 raise → hard
        self.write("Service/app/modules/alpha/__init__.py")
        self.write(
            "Service/app/modules/alpha/api.py",
            textwrap.dedent(
                """
                from fastapi import APIRouter

                router = APIRouter()


                @router.post("/api/v1/alpha")
                def create_alpha():
                    raise ServiceError("STATE_CONFLICT", "冲突", status_code=409)
                """
            ),
        )
        # beta：只经兜底 helper → excluded（不在清单里）
        self.write("Service/app/modules/beta/__init__.py")
        self.write("Service/app/modules/beta/api.py", _handler_using_fallback("/api/v1/beta"))
        # gamma：直 raise（本会进 hard），但入 qualified 清单 → 归 qualified，
        # 语义是「hard 可达、但人工定性为该状态构造不出来」（如 privacy 两格）
        self.write("Service/app/modules/gamma/__init__.py")
        self.write(
            "Service/app/modules/gamma/api.py",
            textwrap.dedent(
                """
                from fastapi import APIRouter

                router = APIRouter()


                @router.post("/api/v1/gamma")
                def create_gamma():
                    raise ServiceError("STATE_CONFLICT", "冲突", status_code=409)
                """
            ),
        )

        review_date = datetime.now(UTC).date().isoformat()
        self.write(
            "docs/quality/negative-coverage-qualified.json",
            json.dumps(
                {
                    "version": 1,
                    "entries": [
                        {
                            "method": "POST",
                            "path": "/api/v1/gamma",
                            "status": 409,
                            "reason": "只经 IntegrityError 兜底 helper，产品面无可构造路径",
                            "evidence": ["Service/app/modules/gamma/api.py:1"],
                            "review_date": review_date,
                            "reviewer": "fixture",
                            "ledger_ref": "fixture/§1",
                            "recheck_days": 30,
                        }
                    ],
                }
            ),
        )

        result = self.run_scanner()

        self.assertEqual(result.returncode, 0, result.stderr)
        # 三栏：hard 1（alpha）、qualified 1（gamma）、excluded 1（beta）
        self.assertEqual(self.bins(result.stdout, "409"), (1, 1, 1))
        # 有效分母 = hard + qualified = 2；beta 的 409 不算缺口
        self.assertEqual(self.row(result.stdout, "409"), (2, 0, 2))
        self.assertIn("qualified 明细", result.stdout, result.stdout)

    def test_qualified_marking_excluded_cell_fails_closed(self):
        """只在兜底 helper 里可达的格子若被写进 qualified，必须 exit 2。

        这正是 `members/invitations` 那类格的安全带：它的 409 只来自
        IntegrityError 兜底（excluded），把它标成 qualified 等于把「构造不出来」
        和「靠兜底才可达」两件事混为一谈，复查的人会顺着错行号查不到原因。
        """
        self.contract(
            {
                "/api/v1/beta": {"post": {"responses": {"409": {}}}},
            }
        )
        self.write("Service/app/modules/__init__.py")
        self.write("Service/app/modules/common/__init__.py")
        self.write("Service/app/modules/common/errors.py", _fallback_helper(409))
        self.write("Service/app/modules/beta/__init__.py")
        self.write("Service/app/modules/beta/api.py", _handler_using_fallback("/api/v1/beta"))
        review_date = datetime.now(UTC).date().isoformat()
        self.write(
            "docs/quality/negative-coverage-qualified.json",
            json.dumps(
                {
                    "version": 1,
                    "entries": [
                        {
                            "method": "POST",
                            "path": "/api/v1/beta",
                            "status": 409,
                            "reason": "只经兜底 helper",
                            "evidence": ["Service/app/modules/beta/api.py:1"],
                            "review_date": review_date,
                            "reviewer": "fixture",
                            "ledger_ref": "fixture/§2",
                            "recheck_days": 30,
                        }
                    ],
                }
            ),
        )

        result = self.run_scanner()

        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("与 excluded 冲突", result.stdout + result.stderr)

    # ---- ④ 确定性 ----

    def test_two_runs_are_byte_identical(self):
        """同一输入两遍 stdout 必须逐字节相同，否则六行不可复现。"""
        self.contract({"/api/v1/alpha": {"post": {"responses": {"200": {}, "409": {}}}}})
        self.write("Service/app/modules/__init__.py")
        self.write("Service/app/modules/alpha/__init__.py")
        self.write(
            "Service/app/modules/alpha/api.py",
            textwrap.dedent(
                """
                from fastapi import APIRouter

                router = APIRouter()


                @router.post("/api/v1/alpha")
                def create_alpha():
                    raise ServiceError("STATE_CONFLICT", "冲突", status_code=409)
                """
            ),
        )

        first = self.run_scanner()
        second = self.run_scanner()

        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(
            first.stdout.encode("utf-8"),
            second.stdout.encode("utf-8"),
            "两遍输出不一致：扫描器含非确定性来源（集合遍历/时间戳/路径顺序）",
        )

    # ---- 空集合法：qualified 清单 entries=[] 不得当错误，且必须显式打 qualified=0 ----

    def test_empty_qualified_entries_is_legal_and_prints_zero(self):
        """`entries: []` 是合法状态：exit 0，且必须显式打一行 qualified=0。"""
        self.contract({"/api/v1/alpha": {"post": {"responses": {"409": {}}}}})
        self.write("Service/app/modules/__init__.py")
        self.write("Service/app/modules/alpha/__init__.py")
        self.write(
            "Service/app/modules/alpha/api.py",
            textwrap.dedent(
                """
                from fastapi import APIRouter

                router = APIRouter()


                @router.post("/api/v1/alpha")
                def create_alpha():
                    raise ServiceError("STATE_CONFLICT", "冲突", status_code=409)
                """
            ),
        )

        result = self.run_scanner()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("qualified=0", result.stdout, result.stdout)


if __name__ == "__main__":
    unittest.main()
