"""Manage the reusable headless Chrome endpoint used by browser acceptance."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterable
from contextlib import contextmanager
from pathlib import Path

DEFAULT_RUNTIME = Path(f"/tmp/wa-acceptance-browser-{os.getuid()}")
DEFAULT_PROFILE = DEFAULT_RUNTIME / "profile"
DEFAULT_PID = DEFAULT_RUNTIME / "browser.pid"
DEFAULT_LOG = DEFAULT_RUNTIME / "browser.log"


def _require_linux() -> None:
    if sys.platform != "linux":
        raise RuntimeError("The managed acceptance browser requires Linux /proc")


@contextmanager
def _private_directory(path: Path, *, create: bool = False):
    path = path.absolute()
    descriptor = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for index, name in enumerate(path.parts[1:]):
            if name == "..":
                raise PermissionError(f"Parent traversal is forbidden: {path}")
            if create:
                try:
                    os.mkdir(name, mode=0o700, dir_fd=descriptor)
                except FileExistsError:
                    pass
            child = os.open(
                name,
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                dir_fd=descriptor,
            )
            os.close(descriptor)
            descriptor = child
            metadata = os.fstat(descriptor)
            final = index == len(path.parts) - 2
            # 浏览器凭据和运行文件只存放在本人独占目录；祖先不能被其他用户替换。
            if final:
                safe = metadata.st_uid == os.getuid() and stat.S_IMODE(metadata.st_mode) == 0o700
            else:
                shared_tmp = bool(metadata.st_mode & stat.S_ISVTX)
                safe = shared_tmp or (
                    metadata.st_uid in {0, os.getuid()} and not metadata.st_mode & 0o022
                )
            if not safe:
                raise PermissionError(f"Unsafe runtime directory: {path}")
        if path == Path(path.anchor):
            raise PermissionError("A filesystem root cannot be a runtime directory")
        yield descriptor
    finally:
        os.close(descriptor)


@contextmanager
def _private_file(path: Path, flags: int):
    with _private_directory(path.parent) as directory:
        descriptor = os.open(
            path.name,
            flags | os.O_NOFOLLOW | os.O_NONBLOCK,
            0o600,
            dir_fd=directory,
        )
        try:
            metadata = os.fstat(descriptor)
            if (
                not stat.S_ISREG(metadata.st_mode)
                or metadata.st_uid != os.getuid()
                or stat.S_IMODE(metadata.st_mode) != 0o600
                or metadata.st_nlink != 1
            ):
                raise PermissionError(f"Unsafe runtime file: {path}")
            yield descriptor
        finally:
            os.close(descriptor)


def _read_pid(pid_file: Path) -> int | None:
    try:
        with _private_file(pid_file, os.O_RDONLY) as descriptor:
            value = os.read(descriptor, 64).decode("ascii").strip()
    except FileNotFoundError:
        return None
    if not value.isdecimal() or not 1 < int(value) <= 2**31 - 1:
        raise ValueError(f"Invalid managed PID file: {pid_file}")
    return int(value)


def _remove_pid(pid_file: Path) -> None:
    with _private_directory(pid_file.parent) as directory:
        os.unlink(pid_file.name, dir_fd=directory)


def find_browser(candidates: Iterable[Path | str]) -> Path:
    for candidate in candidates:
        value = Path(candidate).expanduser()
        if value.is_file():
            return value.resolve()
        found = shutil.which(str(candidate))
        if found:
            return Path(found).resolve()
    raise FileNotFoundError(
        "Chrome/Chromium not found; install google-chrome or chromium on the acceptance host"
    )


def browser_command(browser: Path, *, port: int, profile: Path) -> list[str]:
    return [
        str(browser),
        "--headless=new",
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        "--remote-debugging-address=127.0.0.1",
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile}",
        "about:blank",
    ]


def _cdp_ready(url: str, timeout: float = 0.5) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"{url}/json/version", timeout=timeout) as response:
            payload = json.load(response)
    except (OSError, ValueError):
        return False
    return isinstance(payload, dict) and bool(payload.get("webSocketDebuggerUrl"))


def process_command_matches(
    command: Iterable[bytes],
    *,
    port: int,
    profile: Path,
) -> bool:
    arguments = list(command)
    if len(arguments) == 1:
        try:
            arguments = [os.fsencode(value) for value in shlex.split(os.fsdecode(arguments[0]))]
        except ValueError:
            return False
    port_arguments = [value for value in arguments if value.startswith(b"--remote-debugging-port=")]
    profile_arguments = [value for value in arguments if value.startswith(b"--user-data-dir=")]
    return (
        port_arguments == [f"--remote-debugging-port={port}".encode()]
        and profile_arguments == [os.fsencode(f"--user-data-dir={profile}")]
    )


def _pid_owns_endpoint(pid: int, port: int, profile: Path) -> bool:
    try:
        process_dir = Path(f"/proc/{pid}")
        if process_dir.stat().st_uid != os.getuid():
            return False
        command = (process_dir / "cmdline").read_bytes().rstrip(b"\0").split(b"\0")
        if not process_command_matches(command, port=port, profile=profile):
            return False
        sockets = {
            descriptor.readlink().name
            for descriptor in (process_dir / "fd").iterdir()
            if descriptor.is_symlink()
        }
        # 端口响应不能证明归属：必须由受管进程本人持有该 loopback 监听 socket。
        for table, address in (("tcp", "0100007F"), ("tcp6", "00000000000000000000000001000000")):
            for line in (process_dir / "net" / table).read_text(encoding="ascii").splitlines()[1:]:
                fields = line.split()
                if (
                    fields[1] == f"{address}:{port:04X}"
                    and fields[3] == "0A"
                    and int(fields[7]) == os.getuid()
                    and f"socket:[{fields[9]}]" in sockets
                ):
                    return True
    except OSError:
        return False
    return False


def status(*, port: int, profile: Path, pid_file: Path) -> dict[str, object]:
    _require_linux()
    pid = _read_pid(pid_file)
    managed = pid is not None and _pid_owns_endpoint(pid, port, profile)
    ready = _cdp_ready(f"http://127.0.0.1:{port}")
    return {
        "status": "ready" if managed and ready else "unmanaged" if ready else "not_ready",
        "cdp_url": f"http://127.0.0.1:{port}",
        "pid": pid,
        "pid_file": str(pid_file),
        "profile": str(profile),
    }


def start(*, port: int, profile: Path, pid_file: Path, log_file: Path) -> dict[str, object]:
    _require_linux()
    profile, pid_file, log_file = (path.absolute() for path in (profile, pid_file, log_file))
    for directory in {profile, pid_file.parent, log_file.parent}:
        with _private_directory(directory, create=True):
            pass
    pid = _read_pid(pid_file)
    # 日志也先校验，不能让预置链接在 Chrome 启动后接收输出。
    with _private_file(log_file, os.O_WRONLY | os.O_APPEND | os.O_CREAT):
        pass
    cdp_url = f"http://127.0.0.1:{port}"
    if _cdp_ready(cdp_url):
        if pid is None or not _pid_owns_endpoint(pid, port, profile):
            raise RuntimeError(f"CDP endpoint is not managed: {cdp_url}")
        return {
            "status": "already_running", "cdp_url": cdp_url, "pid": pid,
            "profile": str(profile), "pid_file": str(pid_file), "log": str(log_file),
        }
    if pid is not None:
        if Path(f"/proc/{pid}").exists():
            raise RuntimeError(f"Managed PID is still alive without a ready endpoint: {pid}")
        _remove_pid(pid_file)

    browser = find_browser(
        (
            "google-chrome",
            "chromium",
            "chromium-browser",
            "/usr/bin/google-chrome",
            "/usr/bin/chromium",
        )
    )
    with _private_file(log_file, os.O_WRONLY | os.O_APPEND) as log:
        process = subprocess.Popen(
            browser_command(browser, port=port, profile=profile),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    for _ in range(40):
        if _cdp_ready(cdp_url) and _pid_owns_endpoint(process.pid, port, profile):
            with _private_file(pid_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL) as descriptor:
                os.write(descriptor, f"{process.pid}\n".encode("ascii"))
            return {
                "status": "started",
                "pid": process.pid,
                "browser": str(browser),
                "cdp_url": cdp_url,
                "profile": str(profile),
                "pid_file": str(pid_file),
                "log": str(log_file),
            }
        if process.poll() is not None:
            break
        time.sleep(0.25)
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
    raise RuntimeError(f"Chrome CDP did not become ready; inspect {log_file}")


def stop(*, port: int, profile: Path, pid_file: Path) -> dict[str, str]:
    _require_linux()
    profile, pid_file = profile.absolute(), pid_file.absolute()
    pid = _read_pid(pid_file)
    if pid is None:
        return {"status": "not_running"}
    if not _pid_owns_endpoint(pid, port, profile):
        _remove_pid(pid_file)
        return {"status": "stale_pid_removed"}
    os.kill(pid, 15)
    for _ in range(20):
        if not Path(f"/proc/{pid}").exists():
            break
        time.sleep(0.1)
    _remove_pid(pid_file)
    return {"status": "stopped", "pid": str(pid)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("start", "stop", "status"))
    parser.add_argument("--port", type=int, default=19226)
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE)
    parser.add_argument("--pid-file", type=Path, default=DEFAULT_PID)
    parser.add_argument("--log-file", type=Path, default=DEFAULT_LOG)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    args.profile = args.profile.absolute()
    args.pid_file = args.pid_file.absolute()
    args.log_file = args.log_file.absolute()

    if args.action == "start":
        result = start(
            port=args.port,
            profile=args.profile,
            pid_file=args.pid_file,
            log_file=args.log_file,
        )
    elif args.action == "stop":
        result = stop(port=args.port, profile=args.profile, pid_file=args.pid_file)
    else:
        result = status(port=args.port, profile=args.profile, pid_file=args.pid_file)
        result["log"] = str(args.log_file)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        raise SystemExit(0 if result["status"] == "ready" else 1)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
