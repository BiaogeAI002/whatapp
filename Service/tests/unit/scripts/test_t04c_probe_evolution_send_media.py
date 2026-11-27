"""T04-C：探测脚本的主机守卫、能力映射与 dry-run 语义。"""

import importlib.util
import ipaddress
import json
import sys
from pathlib import Path

import pytest

SCRIPT_PATH = (
    Path(__file__).resolve().parents[3]
    / "scripts"
    / "probe_evolution_send_media.py"
)
sys.path.insert(0, str(SCRIPT_PATH.parent))
SPEC = importlib.util.spec_from_file_location(
    "probe_evolution_send_media", SCRIPT_PATH
)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


@pytest.fixture()
def no_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """单位测试不触网：IP 原样回显，域名一律当作不可解析。

    真实 `socket.gethostbyname` 在无网络/DNS 超时环境下单次要等约 10 秒，
    这两条用例因此各占 10.01s，占了整轮 tests/unit 的 74%。
    """

    class _Resolver:
        @staticmethod
        def gethostbyname(host: str) -> str:
            try:
                ipaddress.ip_address(host)
            except ValueError:
                raise OSError("unresolvable in unit tests") from None
            return host

    monkeypatch.setattr(MODULE, "socket", _Resolver)


@pytest.mark.parametrize(
    "host",
    ["127.0.0.1", "localhost", "::1", "10.0.0.5", "192.168.1.10", "172.16.3.4"],
)
def test_host_is_private_accepts_loopback_and_private_ranges(
    host: str, no_dns: None
) -> None:
    assert MODULE._host_is_private(host) is True


@pytest.mark.parametrize("host", ["8.8.8.8", "example.invalid"])
def test_host_is_private_rejects_public_or_unresolvable(
    host: str, no_dns: None
) -> None:
    assert MODULE._host_is_private(host) is False


@pytest.mark.parametrize(
    ("status", "supported", "expected"),
    [
        ("probed", True, "supported"),
        ("probed", False, "unsupported"),
        ("probed", None, "unverified"),
        ("dry_run", None, None),
        ("not_run", None, None),
        ("refused", None, None),
        ("error", None, None),
    ],
)
def test_capability_is_derived_and_never_overstated(
    status: str,
    supported: bool | None,
    expected: str | None,
) -> None:
    payload = MODULE._result(
        status=status,
        reachable=None,
        supported=supported,
        http_status=None,
        error_code=None,
    )
    assert payload["capability"] == expected
    # unverified 必须是 supported=null，不能写成 false。
    if status == "probed" and supported is None:
        assert payload["supported"] is None


def test_not_run_writes_artifact_without_network(tmp_path: Path) -> None:
    code = MODULE.main(
        ["--not-run", "窗口未开", "--output-dir", str(tmp_path)]
    )
    assert code == 0
    artifact = next(tmp_path.glob("not_run-*.json"))
    payload = json.loads(artifact.read_text())
    assert payload["status"] == "not_run"
    assert payload["supported"] is None
    assert payload["capability"] is None


def test_live_probe_without_confirm_stays_dry(tmp_path: Path) -> None:
    media = tmp_path / "tiny.png"
    media.write_bytes(b"\x89PNG\r\n\x1a\nprobe")
    code = MODULE.main(
        [
            "--connection",
            "wa-probe",
            "--recipient",
            "8613800000000",
            "--file",
            str(media),
            "--output-dir",
            str(tmp_path),
        ]
    )
    assert code == 0
    artifact = next(tmp_path.glob("dry_run-*.json"))
    payload = json.loads(artifact.read_text())
    assert payload["status"] == "dry_run"
    assert payload["error_code"] == "confirm_live_send_required"
    assert payload["capability"] is None


def test_confirm_live_send_refuses_public_host_before_network(
    tmp_path: Path,
    no_dns: None,
) -> None:
    media = tmp_path / "tiny.png"
    media.write_bytes(b"\x89PNG\r\n\x1a\nprobe")
    code = MODULE.main(
        [
            "--connection",
            "wa-probe",
            "--recipient",
            "8613800000000",
            "--file",
            str(media),
            "--base-url",
            "https://example.invalid",
            "--api-key",
            "probe-key",
            "--confirm-live-send",
            "--output-dir",
            str(tmp_path),
        ]
    )
    assert code == 2
    artifact = next(tmp_path.glob("probe-*.json"))
    payload = json.loads(artifact.read_text())
    assert payload["status"] == "refused"
    assert payload["error_code"] == "probe_host_not_private"
    assert payload["supported"] is None
