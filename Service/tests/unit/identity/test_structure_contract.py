"""Accepted source roots stay stable while domain internals remain maintainable."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
SERVICE = ROOT / "Service"


def test_identity_module_has_focused_service_boundaries():
    identity = SERVICE / "app" / "modules" / "identity"
    expected = {
        identity / "repository.py",
        identity / "services" / "__init__.py",
        identity / "services" / "common.py",
        identity / "services" / "sessions.py",
        identity / "services" / "authentication.py",
        identity / "services" / "enrollment.py",
        identity / "services" / "rotation.py",
    }
    assert all(path.exists() for path in expected)
    assert len((identity / "service.py").read_text(encoding="utf-8").splitlines()) <= 120
    for path in expected - {identity / "services" / "__init__.py"}:
        assert len(path.read_text(encoding="utf-8").splitlines()) <= 320, path


def test_backend_tests_are_layered_by_responsibility():
    expected = {
        SERVICE / "tests" / "unit" / "core",
        SERVICE / "tests" / "unit" / "contracts",
        SERVICE / "tests" / "unit" / "identity",
        SERVICE / "tests" / "unit" / "migrations",
        SERVICE / "tests" / "integration" / "contracts",
        SERVICE / "tests" / "integration" / "identity",
    }
    assert all(path.is_dir() for path in expected)


def test_frontend_apps_share_app_and_auth_feature_layout():
    for app_root in (
        ROOT / "vue" / "admin",
        ROOT / "vue" / "daili",
        ROOT / "vue" / "moban" / "vuedemo",
    ):
        assert (app_root / "src" / "app" / "router" / "index.ts").exists()
        assert (app_root / "src" / "app" / "layout" / "LayoutView.vue").exists()
        assert (app_root / "src" / "features" / "auth" / "views" / "LoginView.vue").exists()
