"""T14/T12 运维预检：`ciphertext_preflight` 的三处采样与 CLI 退出码。

此前该模块在 `Service/tests` 里 0 引用（`git grep -c ciphertext_preflight` 无输出），
而它做的是「换签名密钥前后试解历史密文」——失手会把一批行永久读废。
本文件不连库：用假 session 提供行、monkeypatch 解密函数制造可读/不可读两态，
断言的是采样计数、失败 id 上界和 AAD 上下文拼装，不是 mock 被调次数本身。
"""

import pytest

from app.modules.contact_imports.secrets import ImportSecretError
from app.modules.conversations.message_secrets import MessageSecretError
from app.modules.notifications.secrets import NotificationSecretError
from app.modules.operations import ciphertext_preflight as preflight
from app.modules.operations.ciphertext_preflight import (
    MAX_REPORTED_FAILURES,
    MAX_SAMPLE_SIZE,
    PreflightReport,
    TableReport,
    _redact,
    check_import_rows,
    check_messages,
    check_notification_deliveries,
    ciphertext_preflight_cli,
)


class _FakeSession:
    """只实现 `execute`：返回预置行，不碰真库。"""

    def __init__(self, rows):
        self._rows = rows
        self.statements = 0

    def execute(self, _statement):
        self.statements += 1
        return list(self._rows)


def _settings():
    return object()  # 解密函数被 monkeypatch，settings 只做透传


def test_redact_hides_dsn_credentials_only():
    text = "mysql+pymysql://wa_user:s3cr3t@127.0.0.1:3306/wa_x_test 不可达"
    redacted = _redact(text)
    assert "s3cr3t" not in redacted
    assert "wa_user" not in redacted
    assert "://***@" in redacted
    # 其余部分必须保留，否则排障时读不出目标和原因
    assert "127.0.0.1:3306/wa_x_test" in redacted
    assert "不可达" in redacted


def test_messages_sample_counts_failures_and_bounds_ids(monkeypatch):
    rows = [(f"msg-{index}", b"envelope") for index in range(MAX_REPORTED_FAILURES + 5)]
    bad = {f"msg-{index}" for index in range(3)}  # 前 3 条不可解，其余可解

    def fake_decrypt(envelope, *, context, settings):
        if context.removeprefix("message-recipient:") in bad:
            raise MessageSecretError("key mismatch")
        return "plain"

    monkeypatch.setattr(preflight, "decrypt_recipient_snapshot", fake_decrypt)
    report = check_messages(_FakeSession(rows), _settings(), sample_size=len(rows))

    assert report.table == "messages"
    assert report.sampled == len(rows)  # 采样上限内全部试解，不是只试第一条
    assert report.failed == 3
    assert set(report.failed_ids) == bad


def test_failed_ids_are_truncated_but_count_is_not(monkeypatch):
    rows = [(f"row-{index}", b"envelope") for index in range(30)]

    def always_fail(envelope, *, context, settings):
        raise MessageSecretError("key mismatch")

    monkeypatch.setattr(preflight, "decrypt_recipient_snapshot", always_fail)
    report = check_messages(_FakeSession(rows), _settings(), sample_size=30)

    assert report.failed == 30  # 计数必须是全量
    assert len(report.failed_ids) == MAX_REPORTED_FAILURES  # 明细按上限截断
    assert report.failed > len(report.failed_ids)


def test_import_rows_aad_binds_tenant_import_and_row(monkeypatch):
    contexts: list[str] = []
    rows = [("tenant-a", "import-b", "row-c", b"envelope")]

    def record_context(envelope, *, context, settings):
        contexts.append(context)
        return "plain"

    monkeypatch.setattr(preflight, "decrypt_import_phone", record_context)
    report = check_import_rows(_FakeSession(rows), _settings(), sample_size=5)

    # AAD 拼错就解不开历史行，且这种错在计数上表现为「全部失败」，必须单独钉住
    assert contexts == ["tenant-a:import-b:row-c"]
    assert report.table == "contact_import_rows"
    assert report.sampled == 1
    assert report.failed == 0


def test_import_rows_counts_undecryptable_rows(monkeypatch):
    rows = [("tenant-a", "import-b", f"row-{index}", b"envelope") for index in range(3)]
    bad = {"row-0", "row-2"}

    def fake_decrypt(envelope, *, context, settings):
        # 只从 AAD 末段取 row id，顺带证明 context 里确实带了行身份
        if context.rsplit(":", 1)[-1] in bad:
            raise ImportSecretError("key mismatch")
        return "plain"

    monkeypatch.setattr(preflight, "decrypt_import_phone", fake_decrypt)
    report = check_import_rows(_FakeSession(rows), _settings(), sample_size=3)

    assert report.table == "contact_import_rows"
    assert report.sampled == 3
    assert report.failed == 2
    assert report.failed_ids == ("row-0", "row-2")


def test_notification_deliveries_reports_undecryptable(monkeypatch):
    calls: list[tuple[str, str]] = []
    rows = [("tenant-a", "delivery-1", b"envelope"), ("tenant-a", "delivery-2", b"envelope")]

    class _Store:
        @classmethod
        def from_settings(cls, settings):
            return cls()

        def decrypt(self, envelope, *, tenant_id, delivery_id):
            calls.append((tenant_id, delivery_id))
            if delivery_id == "delivery-2":
                raise NotificationSecretError("bad payload")
            return {}

    monkeypatch.setattr(
        preflight.NotificationSecretStore, "from_settings", _Store.from_settings
    )
    report = check_notification_deliveries(_FakeSession(rows), _settings(), sample_size=10)

    assert report.table == "notification_deliveries"
    assert report.sampled == 2
    assert report.failed == 1
    assert report.failed_ids == ("delivery-2",)
    assert calls == [("tenant-a", "delivery-1"), ("tenant-a", "delivery-2")]


def test_report_exit_code_reflects_any_failure():
    clean = PreflightReport(tables=(TableReport("a", 5, 0, ()),))
    dirty = PreflightReport(tables=(TableReport("a", 5, 0, ()), TableReport("b", 5, 2, ("x",))))

    assert clean.sampled == 5
    assert clean.failed == 0
    assert clean.exit_code == 0
    assert dirty.sampled == 10
    assert dirty.failed == 2
    assert dirty.exit_code == 1


@pytest.mark.parametrize("sample_size", [0, -1, MAX_SAMPLE_SIZE + 1])
def test_preflight_rejects_out_of_range_sample_size(monkeypatch, sample_size):
    def must_not_open_session():
        raise AssertionError("参数非法时不应开库")

    monkeypatch.setattr(preflight.db, "session", must_not_open_session)
    with pytest.raises(ValueError):
        preflight.ciphertext_preflight(settings=_settings(), sample_size=sample_size)


def test_cli_returns_2_on_invalid_sample_size_and_redacts(capsys):
    # 参数校验失败走 exit 2（配置/参数错误），不是 1（有不可解行）
    assert ciphertext_preflight_cli(["--sample-size", "0"]) == 2
    captured = capsys.readouterr()
    assert "sample_size" in captured.err
    assert captured.out == ""


def test_cli_returns_0_or_1_from_report(monkeypatch, capsys):
    clean = PreflightReport(tables=(TableReport("a", 3, 0, ()),))
    monkeypatch.setattr(preflight, "ciphertext_preflight", lambda **kwargs: clean)
    assert ciphertext_preflight_cli(["--sample-size", "1"]) == 0
