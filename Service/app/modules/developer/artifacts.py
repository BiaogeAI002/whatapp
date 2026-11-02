"""Version-controlled F08.03-A developer artifacts."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

_SERVICE_ROOT = Path(__file__).resolve().parents[3]
_REPOSITORY_ROOT = _SERVICE_ROOT.parent


@dataclass(frozen=True)
class DeveloperArtifact:
    filename: str
    content: bytes
    sha256: str

    @property
    def etag(self) -> str:
        return f'"sha256:{self.sha256}"'


def _load(path: Path, *, filename: str) -> DeveloperArtifact:
    try:
        content = path.read_bytes()
    except OSError as exc:
        raise RuntimeError(f"developer artifact is unavailable: {filename}") from exc
    return DeveloperArtifact(
        filename=filename,
        content=content,
        sha256=sha256(content).hexdigest(),
    )


def load_specification() -> DeveloperArtifact:
    # 下载固定评审工件，避免把运行时路由或租户数据动态写入开发者契约。
    return _load(
        _REPOSITORY_ROOT / "docs" / "api" / "OPENAPI-31.json",
        filename="whatsapp-platform-openapi-3.1.json",
    )


def load_demo() -> DeveloperArtifact:
    # 示例只含占位请求，真实密钥、Cookie、号码和租户标识不会进入下载内容。
    return _load(
        _SERVICE_ROOT / "contracts" / "developer-demo-f08.03a.json",
        filename="whatsapp-platform-demo-f08.03a.json",
    )
