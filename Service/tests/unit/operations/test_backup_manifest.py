"""T14-A manifest, encryption and archive safety."""

import json
import tarfile
from pathlib import Path

import pytest

from app.modules.operations.backup import (
    BackupError,
    build_file_manifest,
    create_archive,
    decrypt_archive,
    encrypt_archive,
    load_manifest,
    restore,
    safe_extract_archive,
    sha256_file,
    verify_file_manifest,
)


def test_file_manifest_is_sorted_and_detects_tampering(tmp_path: Path):
    private = tmp_path / "private"
    (private / "nested").mkdir(parents=True)
    (private / "b.txt").write_text("b", encoding="utf-8")
    (private / "nested" / "a.txt").write_text("a", encoding="utf-8")

    entries = build_file_manifest(private)

    assert [entry.path for entry in entries] == ["b.txt", "nested/a.txt"]
    verify_file_manifest(private, entries)
    (private / "nested" / "a.txt").write_text("changed", encoding="utf-8")
    with pytest.raises(BackupError, match="hash mismatch"):
        verify_file_manifest(private, entries)


def test_archive_extraction_rejects_parent_path(tmp_path: Path):
    archive = tmp_path / "evil.tar.gz"
    source = tmp_path / "evil.txt"
    source.write_text("secret", encoding="utf-8")
    with tarfile.open(archive, "w:gz") as bundle:
        info = tarfile.TarInfo("../outside.txt")
        payload = source.read_bytes()
        info.size = len(payload)
        bundle.addfile(info, fileobj=__import__("io").BytesIO(payload))

    with pytest.raises(BackupError, match="unsafe archive path"):
        safe_extract_archive(archive, tmp_path / "out")


@pytest.mark.parametrize(
    "member_type",
    [tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.CHRTYPE],
)
def test_archive_extraction_rejects_links_and_devices(
    tmp_path: Path,
    member_type: bytes,
):
    archive = tmp_path / "unsafe-member.tar.gz"
    with tarfile.open(archive, "w:gz") as bundle:
        info = tarfile.TarInfo("member")
        info.type = member_type
        info.linkname = "/tmp/outside"
        bundle.addfile(info)

    with pytest.raises(BackupError, match="unsafe archive member type"):
        safe_extract_archive(archive, tmp_path / "out")


def test_archive_encryption_roundtrip_and_manifest(tmp_path: Path):
    root = tmp_path / "snapshot"
    root.mkdir()
    (root / "private").mkdir()
    (root / "private" / "a.txt").write_text("alpha", encoding="utf-8")
    (root / "manifest.json").write_text(
        json.dumps(
            {"format_version": 1, "files": []},
            indent=2,
        ),
        encoding="utf-8",
    )
    plain = tmp_path / "snapshot.tar.gz"
    encrypted = tmp_path / "snapshot.tar.gz.gpg"
    restored_plain = tmp_path / "restored.tar.gz"
    create_archive(root, plain)
    encrypt_archive(plain, encrypted, "acceptance-passphrase")
    decrypt_archive(encrypted, restored_plain, "acceptance-passphrase")
    extracted = tmp_path / "extracted"
    safe_extract_archive(restored_plain, extracted)

    assert sha256_file(plain) == sha256_file(restored_plain)
    assert (extracted / "private" / "a.txt").read_text(encoding="utf-8") == "alpha"
    assert load_manifest(extracted)["format_version"] == 1


def test_manifest_rejects_unsupported_version(tmp_path: Path):
    (tmp_path / "manifest.json").write_text(
        json.dumps({"format_version": 2}),
        encoding="utf-8",
    )
    with pytest.raises(BackupError, match="unsupported"):
        load_manifest(tmp_path)


def test_manifest_rejects_extra_file(tmp_path: Path):
    root = tmp_path / "private"
    root.mkdir()
    (root / "a.txt").write_text("a", encoding="utf-8")
    entries = build_file_manifest(root)
    (root / "extra.txt").write_text("extra", encoding="utf-8")

    with pytest.raises(BackupError, match="file set mismatch"):
        verify_file_manifest(root, entries)


def test_manifest_rejects_missing_root_and_reserved_names(tmp_path: Path):
    with pytest.raises(BackupError, match="does not exist"):
        build_file_manifest(tmp_path / "missing")
    reserved = tmp_path / "reserved"
    reserved.mkdir()
    (reserved / "manifest.json").write_text("{}", encoding="utf-8")
    with pytest.raises(BackupError, match="reserved"):
        build_file_manifest(reserved)


def test_file_manifest_rejects_symlinks(tmp_path: Path):
    private = tmp_path / "private"
    private.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    (private / "linked.txt").symlink_to(outside)

    with pytest.raises(BackupError, match="symbolic link"):
        build_file_manifest(private)


def test_file_manifest_rejects_symlink_root(tmp_path: Path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("outside", encoding="utf-8")
    private = tmp_path / "private"
    private.symlink_to(outside, target_is_directory=True)

    with pytest.raises(BackupError, match="symbolic link"):
        build_file_manifest(private)


def test_encryption_requires_passphrase(tmp_path: Path):
    source = tmp_path / "source.bin"
    source.write_bytes(b"x")
    with pytest.raises(BackupError, match="passphrase"):
        encrypt_archive(source, tmp_path / "out.waenc", "")
    with pytest.raises(BackupError, match="passphrase"):
        decrypt_archive(source, tmp_path / "out.bin", "")


def test_restore_requires_worker_shutdown_confirmation(tmp_path: Path):
    with pytest.raises(BackupError, match="worker shutdown"):
        restore(
            encrypted=tmp_path / "missing.waenc",
            target_url=(
                "mysql+pymysql://root:root@127.0.0.1:3306/"
                "restore_target_test"
            ),
            private_dir=tmp_path / "restore",
            passphrase="passphrase",
            mysql_command=["mysql"],
            workers_stopped=False,
        )


def test_encrypted_archive_rejects_wrong_passphrase(tmp_path: Path):
    source = tmp_path / "source.bin"
    source.write_bytes(b"authenticated content")
    encrypted = tmp_path / "source.waenc"
    restored = tmp_path / "restored.bin"
    encrypt_archive(source, encrypted, "correct-passphrase")

    with pytest.raises(BackupError, match="authentication failed"):
        decrypt_archive(encrypted, restored, "wrong-passphrase")


def test_encrypted_archive_rejects_missing_final_authentication(tmp_path):
    import struct
    source = tmp_path / "source.bin"
    source.write_bytes(b"bounded backup bytes")
    encrypted = tmp_path / "source.waenc"
    encrypt_archive(source, encrypted, "backup-passphrase")
    envelope = encrypted.read_bytes()
    first_length = struct.unpack(">I", envelope[29:33])[0]
    encrypted.write_bytes(envelope[:33 + first_length])
    with pytest.raises(BackupError):
        decrypt_archive(encrypted, tmp_path / "restored.bin", "backup-passphrase")


def test_encrypted_archive_rejects_header_only(tmp_path):
    source = tmp_path / "source.bin"
    source.write_bytes(b"backup content")
    encrypted = tmp_path / "source.waenc"
    encrypt_archive(source, encrypted, "backup-passphrase")
    encrypted.write_bytes(encrypted.read_bytes()[:29])
    with pytest.raises(BackupError):
        decrypt_archive(encrypted, tmp_path / "restored.bin", "backup-passphrase")
