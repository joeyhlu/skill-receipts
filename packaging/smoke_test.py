"""Tries the packaged app: python packaging/smoke_test.py (SkillReceipts-Setup.exe | dist/SkillReceipts)

An installer is installed into a temporary folder and removed again at the end.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as win
import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

PORT = 8799


def windows_of(pid: int) -> list[str]:
    """Class names of the visible windows titled "Skill Receipts" that a process has open."""
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(win.BOOL, win.HWND, win.LPARAM)
    def look(handle, _):
        owner = win.DWORD()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        title, kind = ctypes.create_unicode_buffer(200), ctypes.create_unicode_buffer(200)
        user32.GetWindowTextW(handle, title, 200)
        user32.GetClassNameW(handle, kind, 200)
        if owner.value == pid and title.value == "Skill Receipts" and user32.IsWindowVisible(handle):
            found.append(kind.value)
        return True

    user32.EnumWindows(look, 0)
    return found


def get(path: str) -> bytes:
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/{path}", timeout=10) as answer:
        return answer.read()


def try_command_line(folder: Path) -> None:
    program = folder / "skill-receipts.exe"
    assert b"scan" in subprocess.run([program, "--help"], capture_output=True, check=True, timeout=120).stdout
    server = subprocess.Popen([program, "serve", "--port", str(PORT), "--quiet"])
    try:
        for _ in range(60):
            try:
                page = get("")
                break
            except OSError:
                time.sleep(0.5)
        else:
            raise AssertionError("the site did not come up")
        assert b"<title>Skill Receipts" in page
        listed = json.loads(get("data/version.json"))["listed"]
        assert listed > 1000 and len(get("model/weights.bin")) > 1_000_000
        print(f"the command line works and serves {listed:,} skills")
    finally:
        server.kill()


def try_window(folder: Path) -> None:
    app = subprocess.Popen([folder / "SkillReceipts.exe"])
    try:
        for _ in range(120):
            time.sleep(0.5)
            assert app.poll() is None, f"the app ended by itself with code {app.returncode}"
            if kinds := windows_of(app.pid):
                # "#32770" is a message box: the app saying that it could not open.
                assert "#32770" not in kinds, "the app showed an error message"
                break
        else:
            raise AssertionError("no window appeared")
        time.sleep(5)
        assert app.poll() is None and windows_of(app.pid), "the window did not stay open"
        print("the window opens")
    finally:
        app.kill()


def main() -> None:
    target = Path(sys.argv[1]).resolve()
    if target.is_dir():
        try_command_line(target)
        try_window(target)
        return
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as place:
        folder = Path(place) / "app"
        subprocess.run([target, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/DIR={folder}"], check=True, timeout=600)
        try:
            try_command_line(folder)
            try_window(folder)
        finally:
            time.sleep(2)
            subprocess.run([folder / "unins000.exe", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], check=True, timeout=600)
        print("it installs and uninstalls")


if __name__ == "__main__":
    main()
