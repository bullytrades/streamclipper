"""One-click updates for the PC version: download the newest StreamClipper from GitHub,
copy it over this folder (your streamers, clips and settings in data/ are never touched),
install any new requirements, then restart.
"""
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

REPO = "bullytrades/streamclipper"
BRANCH = "main"
ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = ROOT / "data" / "version.txt"
KEEP = {"data", ".git", ".venv", "venv", "__pycache__"}   # never overwritten


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "StreamClipper-updater"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def installed():
    try:
        return VERSION_FILE.read_text().strip() or None
    except OSError:
        return None


def latest():
    """(commit id, one-line description) of the newest version on GitHub."""
    data = json.loads(_get(f"https://api.github.com/repos/{REPO}/commits/{BRANCH}", timeout=10))
    return data["sha"], data["commit"]["message"].splitlines()[0]


def check():
    """{'available': True/False/None, 'latest': message} - None means we can't tell (old install)."""
    try:
        sha, msg = latest()
    except Exception as e:  # noqa: BLE001 - offline etc.
        return {"available": False, "error": str(e)}
    have = installed()
    return {"available": None if have is None else have != sha, "latest": msg}


def _digest(path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _python():
    """python.exe next to pythonw.exe (pip needs a console-capable python on Windows)."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").exists():
        return str(exe.with_name("python.exe"))
    return sys.executable


def install(log=print):
    """Download and copy in the newest version. Returns the new version's description."""
    sha, msg = latest()
    if (ROOT / ".git").exists():  # installed with git: just pull
        subprocess.run(["git", "-C", str(ROOT), "pull", "--ff-only"], check=True, capture_output=True)
    else:
        log("⬇ downloading the newest StreamClipper…")
        blob = _get(f"https://codeload.github.com/{REPO}/zip/refs/heads/{BRANCH}", timeout=120)
        with tempfile.TemporaryDirectory() as tmp:
            zipfile.ZipFile(io.BytesIO(blob)).extractall(tmp)
            top = next(Path(tmp).iterdir())          # streamclipper-main/
            old_req = _digest(ROOT / "requirements.txt")
            for item in top.iterdir():
                if item.name in KEEP:
                    continue
                dest = ROOT / item.name
                if item.is_dir():
                    shutil.copytree(item, dest, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, dest)
        if _digest(ROOT / "requirements.txt") != old_req:
            log("📦 installing new requirements (this can take a minute)…")
            flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
            subprocess.run([_python(), "-m", "pip", "install", "-q", "-r", str(ROOT / "requirements.txt")],
                           check=False, capture_output=True, **flags)
    # YouTube changes often and blocks old downloaders: always get the newest one
    log("📦 getting the newest YouTube downloader…")
    flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    subprocess.run([_python(), "-m", "pip", "install", "-q", "-U", "yt-dlp[default,curl-cffi]"],
                   check=False, capture_output=True, **flags)
    VERSION_FILE.parent.mkdir(parents=True, exist_ok=True)
    VERSION_FILE.write_text(sha)
    log(f"✅ updated: {msg}")
    return msg


def wait_for_old(port):
    """After an update-restart: wait (up to 30s) for the old StreamClipper to let go of the port."""
    if not os.environ.pop("STREAMCLIPPER_RESTART", None):
        return False
    import socket
    import time
    for _ in range(300):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                pass
        except OSError:
            return True
        time.sleep(0.1)
    return True


def restart():
    """Start a fresh StreamClipper that waits for this one to close, reusing the open window."""
    if Path(sys.argv[0]).name == "__main__.py":       # started as: python -m clipper ...
        cmd = [sys.executable, "-m", "clipper", *sys.argv[1:]]
    else:                                              # started from StreamClipper.pyw / a script
        cmd = [sys.executable, *sys.argv]
    env = {**os.environ, "STREAMCLIPPER_RESTART": "1"}
    flags = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS} \
        if sys.platform == "win32" else {"start_new_session": True}
    subprocess.Popen(cmd, cwd=str(ROOT), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     stdin=subprocess.DEVNULL, **flags)
