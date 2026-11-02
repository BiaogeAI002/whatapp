"""Manage the reusable headless Chrome endpoint used by browser acceptance."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
import urllib.request
from collections.abc import Iterable
from pathlib import Path

DEFAULT_PROFILE = Path("/tmp/wa-acceptance-browser")
DEFAULT_PID = Path("/tmp/wa-acceptance-browser.pid")
DEFAULT_LOG = Path("/tmp/wa-acceptance-browser.log")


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
    joined = b" ".join(command)
    return (
        f"--remote-debugging-port={port}".encode() in joined
        and f"--user-data-dir={profile}".encode() in joined
    )


def _pid_owns_endpoint(pid: int, port: int, profile: Path) -> bool:
    try:
        command = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    except OSError:
        return False
    return process_command_matches(command, port=port, profile=profile)


def start(*, port: int, profile: Path, pid_file: Path, log_file: Path) -> dict[str, object]:
    cdp_url = f"http://127.0.0.1:{port}"
    if _cdp_ready(cdp_url):
        return {"status": "already_running", "cdp_url": cdp_url}

    browser = find_browser(
        (
            "google-chrome",
            "chromium",
            "chromium-browser",
            "/usr/bin/google-chrome",
            "/usr/bin/chromium",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        )
    )
    profile.mkdir(parents=True, exist_ok=True)
    log_file.parent.mkdir(parents=True, exist_ok=True)
    with log_file.open("ab") as log:
        process = subprocess.Popen(
            browser_command(browser, port=port, profile=profile),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    for _ in range(40):
        if _cdp_ready(cdp_url):
            pid_file.write_text(f"{process.pid}\n", encoding="ascii")
            return {
                "status": "started",
                "pid": process.pid,
                "browser": str(browser),
                "cdp_url": cdp_url,
                "profile": str(profile),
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
    if not pid_file.exists():
        return {"status": "not_running"}
    pid = int(pid_file.read_text(encoding="ascii").strip())
    if not _pid_owns_endpoint(pid, port, profile):
        pid_file.unlink(missing_ok=True)
        return {"status": "stale_pid_removed"}
    os.kill(pid, 15)
    for _ in range(20):
        if not Path(f"/proc/{pid}").exists():
            break
        time.sleep(0.1)
    pid_file.unlink(missing_ok=True)
    return {"status": "stopped", "pid": str(pid)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("start", "stop", "status"))
    parser.add_argument("--port", type=int, default=19226)
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE)
    parser.add_argument("--pid-file", type=Path, default=DEFAULT_PID)
    parser.add_argument("--log-file", type=Path, default=DEFAULT_LOG)
    args = parser.parse_args()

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
        ready = _cdp_ready(f"http://127.0.0.1:{args.port}")
        result = {
            "status": "ready" if ready else "not_ready",
            "cdp_url": f"http://127.0.0.1:{args.port}",
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        raise SystemExit(0 if ready else 1)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
