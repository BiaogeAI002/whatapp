"""F10.03-A contact export dataset constraint on real MySQL."""

from alembic import command
from sqlalchemy import inspect


def _dataset_check(engine) -> str:
    constraint = next(
        item
        for item in inspect(engine).get_check_constraints("export_jobs")
        if item["name"] == "chk_export_jobs_dataset"
    )
    return constraint["sqltext"].replace("`", "").lower()


def test_rev24_allows_contact_exports_and_roundtrips(
    isolated_export_migration_engine,
):
    engine, config = isolated_export_migration_engine
    normalized = _dataset_check(engine)
    assert "import_errors" in normalized
    assert "contacts" in normalized

    command.downgrade(config, "c52a8e0f3d21")
    narrowed = _dataset_check(engine)
    assert "import_errors" in narrowed
    assert "contacts" not in narrowed

    command.upgrade(config, "head")
    command.check(config)
