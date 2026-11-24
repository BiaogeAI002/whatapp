import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from acceptance_browser import (
    browser_command,
    find_browser,
    process_command_matches,
)
from test_impact import _git_changed_files, select_impact


class TestImpactSelectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for domain in ("files", "identity"):
            (self.root / "Service/tests/unit" / domain).mkdir(parents=True)
            (self.root / "Service/tests/integration" / domain).mkdir(parents=True)
        (self.root / "Service/tests/unit/files/test_upload.py").write_text("")
        (self.root / "Service/tests/integration/files/test_file_api.py").write_text("")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_module_change_selects_matching_unit_and_integration_directories(self) -> None:
        impact = select_impact(
            ["Service/app/modules/files/scanner.py"],
            root=self.root,
        )

        self.assertEqual(impact.backend_mode, "affected")
        self.assertEqual(
            impact.backend_paths,
            (
                "tests/unit/files",
                "tests/integration/files",
            ),
        )

    def test_shared_core_change_forces_full_backend(self) -> None:
        impact = select_impact(["Service/app/core/config.py"], root=self.root)

        self.assertEqual(impact.backend_mode, "full")
        self.assertEqual(impact.backend_paths, ("tests",))

    def test_module_change_includes_openapi_lock_test(self) -> None:
        contract = self.root / "Service/tests/integration/contracts/test_openapi_lock.py"
        contract.parent.mkdir(parents=True)
        contract.write_text("")

        impact = select_impact(
            ["Service/app/modules/identity/schemas.py"], root=self.root
        )

        self.assertIn(
            "tests/integration/contracts/test_openapi_lock.py", impact.backend_paths
        )

    def test_backend_test_change_selects_only_that_test_file(self) -> None:
        impact = select_impact(
            ["Service/tests/unit/files/test_upload.py"],
            root=self.root,
        )

        self.assertEqual(impact.backend_mode, "affected")
        self.assertEqual(
            impact.backend_paths,
            ("tests/unit/files/test_upload.py",),
        )

    def test_backend_paths_resolve_from_service_cwd(self) -> None:
        for changed_path in (
            "Service/app/modules/files/scanner.py",
            "Service/tests/unit/files/test_upload.py",
            "Service/app/core/config.py",
        ):
            with self.subTest(changed_path=changed_path):
                impact = select_impact([changed_path], root=self.root)
                completed = subprocess.run(
                    [
                        sys.executable,
                        "-c",
                        "import sys; from pathlib import Path; "
                        "sys.exit(not (sys.argv[1:] and "
                        "all(Path(path).exists() for path in sys.argv[1:])))",
                        *impact.backend_paths,
                    ],
                    cwd=self.root / "Service",
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(completed.returncode, 0, impact.backend_paths)

    def test_admin_change_selects_admin_filter(self) -> None:
        impact = select_impact(["vue/admin/src/App.vue"], root=self.root)

        self.assertEqual(impact.frontend_mode, "affected")
        self.assertEqual(impact.frontend_filters, ("@wa/admin",))

    def test_shared_ui_change_selects_all_vue_apps(self) -> None:
        impact = select_impact(["packages/ui/src/Button.vue"], root=self.root)

        self.assertEqual(impact.frontend_mode, "affected")
        self.assertEqual(
            impact.frontend_filters,
            ("@wa/ui", "@wa/admin", "@wa/daili", "@wa/vuedemo"),
        )

    def test_docs_only_change_runs_no_code_suite(self) -> None:
        impact = select_impact(["docs/WORK-LOG.md"], root=self.root)

        self.assertEqual(impact.backend_mode, "none")
        self.assertEqual(impact.frontend_mode, "none")
        self.assertFalse(impact.compose_changed)
        self.assertFalse(impact.tooling_changed)

    def test_api_contract_artifacts_force_full_backend_and_frontend(self) -> None:
        for changed_path in (
            "docs/api/API-CONTRACT.md",
            "docs/api/EVENTS.md",
            "docs/api/OPENAPI-31.json",
        ):
            with self.subTest(changed_path=changed_path):
                impact = select_impact([changed_path], root=self.root)

                self.assertEqual(impact.backend_mode, "full")
                self.assertEqual(impact.backend_paths, ("tests",))
                self.assertEqual(impact.frontend_mode, "full")

    def test_deleted_shared_backend_file_is_included_with_docs_change(self) -> None:
        repository = self.root / "repository"
        (repository / "Service/app/core").mkdir(parents=True)
        (repository / "docs").mkdir()
        shared_file = repository / "Service/app/core/removed.py"
        docs_file = repository / "docs/README.md"
        shared_file.write_text("VALUE = 1\n")
        docs_file.write_text("before\n")
        subprocess.run(["git", "init", "-q"], cwd=repository, check=True)
        subprocess.run(
            ["git", "config", "user.email", "ci@example.invalid"],
            cwd=repository,
            check=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "CI Test"], cwd=repository, check=True
        )
        subprocess.run(["git", "add", "."], cwd=repository, check=True)
        subprocess.run(
            ["git", "commit", "-qm", "base"], cwd=repository, check=True
        )
        base = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repository,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

        shared_file.unlink()
        docs_file.write_text("after\n")
        subprocess.run(["git", "add", "-A"], cwd=repository, check=True)
        subprocess.run(
            ["git", "commit", "-qm", "delete shared code"],
            cwd=repository,
            check=True,
        )
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repository,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

        changed = _git_changed_files(repository, base, head)
        impact = select_impact(changed, root=repository)

        self.assertIn("Service/app/core/removed.py", changed)
        self.assertEqual(impact.backend_mode, "full")
        self.assertEqual(impact.frontend_mode, "none")

    def test_compose_change_is_reported_without_backend_suite(self) -> None:
        impact = select_impact(["infra/t03/compose.yml"], root=self.root)

        self.assertEqual(impact.backend_mode, "none")
        self.assertEqual(impact.frontend_mode, "none")
        self.assertTrue(impact.compose_changed)

    def test_acceptance_python_change_runs_tooling_tests(self) -> None:
        impact = select_impact(
            ["infra/acceptance/smtp_capture.py"],
            root=self.root,
        )

        self.assertEqual(impact.backend_mode, "none")
        self.assertTrue(impact.compose_changed)
        self.assertTrue(impact.tooling_changed)

    def test_makefile_change_runs_tooling_tests(self) -> None:
        impact = select_impact(["Makefile"], root=self.root)

        self.assertEqual(impact.backend_mode, "none")
        self.assertEqual(impact.frontend_mode, "none")
        self.assertTrue(impact.tooling_changed)

    def test_workflow_change_runs_tooling_and_compose_checks(self) -> None:
        for changed_path in (
            ".github/workflows/ci.yml",
            ".github/workflows/ci-full.yml",
        ):
            with self.subTest(changed_path=changed_path):
                impact = select_impact([changed_path], root=self.root)

                self.assertEqual(impact.backend_mode, "full")
                self.assertEqual(impact.frontend_mode, "full")
                self.assertTrue(impact.tooling_changed)
                self.assertTrue(impact.compose_changed)

    def test_unknown_code_path_fails_safe_to_full_both_sides(self) -> None:
        impact = select_impact(["new-runtime/bootstrap.py"], root=self.root)

        self.assertEqual(impact.backend_mode, "full")
        self.assertEqual(impact.frontend_mode, "full")


class AcceptanceBrowserTests(unittest.TestCase):
    def test_find_browser_returns_first_available_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            missing = root / "missing"
            chrome = root / "google-chrome"
            chrome.write_text("")

            self.assertEqual(find_browser((missing, chrome)), chrome)

    def test_browser_command_uses_fixed_cdp_endpoint_and_profile(self) -> None:
        command = browser_command(
            Path("/usr/bin/google-chrome"),
            port=19226,
            profile=Path("/tmp/wa-acceptance-browser"),
        )

        self.assertIn("--remote-debugging-port=19226", command)
        self.assertIn("--remote-debugging-address=127.0.0.1", command)
        self.assertIn("--user-data-dir=/tmp/wa-acceptance-browser", command)
        self.assertEqual(command[-1], "about:blank")

    def test_process_match_accepts_chrome_single_cmdline_argument(self) -> None:
        command = (
            (
                b"/opt/google/chrome/chrome --headless=new "
                b"--remote-debugging-port=19226 "
                b"--user-data-dir=/tmp/wa-acceptance-browser about:blank"
            ),
        )

        self.assertTrue(
            process_command_matches(
                command,
                port=19226,
                profile=Path("/tmp/wa-acceptance-browser"),
            )
        )


if __name__ == "__main__":
    unittest.main()
