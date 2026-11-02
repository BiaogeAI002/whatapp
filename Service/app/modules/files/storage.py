"""Private filesystem adapter for upload quarantine objects."""

import os
from pathlib import Path, PurePosixPath
from typing import BinaryIO, Protocol


class StorageSecurityError(Exception):
    """A storage key would escape the configured private root."""


class PrivateStorage(Protocol):
    def temporary_upload_path(self, storage_key: str) -> Path: ...

    def commit_quarantine(self, storage_key: str) -> None: ...

    def open_quarantine(self, storage_key: str) -> BinaryIO: ...

    def resolve_quarantine_path(self, storage_key: str) -> Path: ...

    def delete(self, storage_key: str) -> None: ...


class LocalPrivateStorage:
    """Local non-public storage with traversal checks and atomic finalization."""

    def __init__(self, root: str | Path):
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(self.root, 0o700)

    def _path(self, storage_key: str) -> Path:
        if not storage_key or storage_key.startswith("/"):
            raise StorageSecurityError("storage key must be relative")
        parts = PurePosixPath(storage_key).parts
        if not parts or any(part in {"", ".", ".."} for part in parts):
            raise StorageSecurityError("storage key contains unsafe path segments")
        candidate = self.root.joinpath(*parts).resolve(strict=False)
        if not candidate.is_relative_to(self.root):
            raise StorageSecurityError("storage key escapes private root")
        return candidate

    def _ensure_private_parent(self, path: Path) -> None:
        current = self.root
        for part in path.parent.relative_to(self.root).parts:
            current = current / part
            if current.exists() and current.is_symlink():
                raise StorageSecurityError("storage path contains a symlink")
            current.mkdir(mode=0o700, exist_ok=True)
            os.chmod(current, 0o700)

    def temporary_upload_path(self, storage_key: str) -> Path:
        final_path = self._path(storage_key)
        self._ensure_private_parent(final_path)
        temporary = final_path.with_name(f"{final_path.name}.part")
        temporary.touch(mode=0o600, exist_ok=True)
        os.chmod(temporary, 0o600)
        return temporary

    def commit_quarantine(self, storage_key: str) -> None:
        final_path = self._path(storage_key)
        temporary = final_path.with_name(f"{final_path.name}.part")
        if not temporary.is_file() or temporary.is_symlink():
            raise FileNotFoundError("temporary upload does not exist")
        os.replace(temporary, final_path)
        os.chmod(final_path, 0o600)
        directory_fd = os.open(final_path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)

    def open_quarantine(self, storage_key: str) -> BinaryIO:
        path = self._path(storage_key)
        if path.is_symlink() or not path.is_file():
            raise FileNotFoundError("quarantine object does not exist")
        return path.open("rb")

    def resolve_quarantine_path(self, storage_key: str) -> Path:
        path = self._path(storage_key)
        if path.is_symlink() or not path.is_file():
            raise FileNotFoundError("quarantine object does not exist")
        return path

    def delete(self, storage_key: str) -> None:
        path = self._path(storage_key)
        temporary = path.with_name(f"{path.name}.part")
        for candidate in (path, temporary):
            if candidate.exists() and not candidate.is_symlink():
                candidate.unlink()
