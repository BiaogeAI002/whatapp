import json
import logging

import pytest

from app.core.config import Settings
from app.core.logging import configure_logging, instance_id, reset_logging_for_tests


@pytest.fixture(autouse=True)
def clean_logging():
    reset_logging_for_tests()
    yield
    reset_logging_for_tests()


def test_settings_validates_log_output_and_limits(tmp_path):
    settings = Settings(
        app_env="test",
        log_output="stdout,file",
        log_dir=str(tmp_path),
        log_max_bytes=4096,
        log_backup_count=2,
    )
    assert settings.log_output == "stdout,file"
    assert settings.log_max_bytes == 4096
    assert settings.log_backup_count == 2

    with pytest.raises(ValueError):
        Settings(app_env="test", log_output="syslog")
    with pytest.raises(ValueError):
        Settings(app_env="test", log_max_bytes=1024)
    with pytest.raises(ValueError):
        Settings(app_env="test", log_backup_count=0)


def test_file_handlers_write_json_with_secure_permissions(tmp_path):
    configure_logging(
        Settings(
            app_env="test",
            log_output="stdout,file",
            log_dir=str(tmp_path),
            log_max_bytes=4096,
            log_backup_count=2,
        )
    )
    logging.getLogger("app.core.request_logging").info(
        "http_access", extra={"event": "http_access", "request_id": "r1", "status": 200}
    )
    logging.getLogger("app.core.errors").error(
        "business_error",
        extra={
            "event": "business_error",
            "request_id": "r2",
            "status": 500,
            "code": "INTERNAL",
        },
    )
    current = instance_id()
    app_path = tmp_path / f"app-{current}.jsonl"
    error_path = tmp_path / f"error-{current}.jsonl"
    for path in (app_path, error_path):
        assert path.exists()
        assert path.stat().st_mode & 0o777 == 0o600
        first = json.loads(path.read_text().splitlines()[0])
        assert first["instance_id"] == current
    assert len(app_path.read_text().splitlines()) == 2
    assert len(error_path.read_text().splitlines()) == 1


def test_repeated_configuration_does_not_duplicate_owned_handlers(tmp_path):
    settings = Settings(app_env="test", log_output="stdout,file", log_dir=str(tmp_path))
    configure_logging(settings)
    configure_logging(settings)
    logging.getLogger("app.core.request_logging").info(
        "http_access", extra={"event": "http_access", "request_id": "r1", "status": 200}
    )
    app_path = tmp_path / f"app-{instance_id()}.jsonl"
    assert len(app_path.read_text().splitlines()) == 1
    root = logging.getLogger()
    owned = [h for h in root.handlers if getattr(h, "_wa_log_owned", False)]
    assert len(owned) == 3


def test_configuration_preserves_unrelated_root_handlers(tmp_path):
    unrelated = logging.StreamHandler()
    root = logging.getLogger()
    root.addHandler(unrelated)
    try:
        configure_logging(Settings(app_env="test", log_output="file", log_dir=str(tmp_path)))
        assert unrelated in root.handlers
    finally:
        root.removeHandler(unrelated)
        unrelated.close()


def test_rotation_keeps_backup_count_and_permissions(tmp_path):
    settings = Settings(
        app_env="test",
        log_output="file",
        log_dir=str(tmp_path),
        log_max_bytes=4096,
        log_backup_count=2,
    )
    configure_logging(settings)
    logger = logging.getLogger("app.core.request_logging")
    for index in range(200):
        logger.info(
            "http_access", extra={"event": "http_access", "request_id": f"r{index}", "status": 200,
                           "path": "/example/{id}", "duration_ms": 1.0, "completed": True}
        )
    backups = sorted(tmp_path.glob(f"app-{instance_id()}.jsonl.*"))
    assert 1 <= len(backups) <= 2
    assert all(path.stat().st_mode & 0o777 == 0o600 for path in backups)
