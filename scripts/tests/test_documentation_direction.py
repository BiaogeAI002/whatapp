import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from check_documentation_consistency import audit_docs


class DocumentationDirectionTests(unittest.TestCase):
    def test_documentation_audit_covers_all_text_and_has_no_broken_links(self):
        result = audit_docs(ROOT)

        self.assertEqual(result["errors"], [])
        self.assertGreater(result["markdown_files"], 0)
        self.assertGreater(result["json_files"], 0)
        self.assertGreater(result["relative_markdown_links"], 0)
        self.assertEqual(result["missing_relative_links"], [])
        self.assertEqual(result["missing_traceability_paths"], [])
        self.assertEqual(result["feature_ids"], result["tracked_feature_ids"])
        self.assertEqual(result["requirements"], result["tracked_requirements"])
        self.assertEqual(
            result["task_ids"],
            [f"T{index:02d}" for index in range(1, 16)],
        )

    def test_direction_guard_blocks_unregistered_or_auxiliary_next_tasks(self):
        guard = (
            ROOT / "docs" / "delivery" / "DEVELOPMENT-DIRECTION-GUARD.md"
        ).read_text(encoding="utf-8")
        rules = (ROOT / "docs" / "AI-RULES.md").read_text(encoding="utf-8")

        self.assertIn("开发方向门禁", rules)
        for required in (
            "未登记切片不得实现",
            "F11.01-A",
            "F19",
            "F21.01-A",
            "审计导出",
            "T07",
            "provider 模板能力",
            "DEC09",
        ):
            self.assertIn(required, guard)
