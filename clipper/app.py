"""Desktop app mode: runs StreamClipper in the background (no console window)
and opens the dashboard in its own app window.

Double-clicking the desktop icon a second time just reopens the window.
Closing the window keeps StreamClipper running in the background (so live
clipping keeps going); use the ⏻ Quit button in the dashboard to stop it.
"""
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

PORT = 5000
URL = f"http://localhost:{PORT}"
ROOT = Path(__file__).resolve().parent.parent


def _running():
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=0.5):
            return True
    except OSError:
        return False


def open_window():
    """Open the dashboard as a standalone app window (Edge/Chrome app mode), else a browser tab."""
    if sys.platform == "win32":
        for exe in ("msedge", "chrome"):
            try:
                # 'start' finds Edge/Chrome through Windows App Paths even when they're not on PATH
                subprocess.run(["cmd", "/c", "start", "", exe, f"--app={URL}", "--window-size=1280,860"],
                               check=True, creationflags=subprocess.CREATE_NO_WINDOW,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
            except (subprocess.CalledProcessError, OSError):
                continue
    else:
        for exe in ("google-chrome", "chromium", "microsoft-edge", "msedge"):
            if shutil.which(exe):
                subprocess.Popen([exe, f"--app={URL}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
        mac_chrome = "/Applications/Google Chrome.app"
        if os.path.exists(mac_chrome):
            subprocess.Popen(["open", "-na", mac_chrome, "--args", f"--app={URL}"])
            return
    webbrowser.open(URL)


def main():
    # With pythonw (no console) there is nowhere to print, so send output to a log file
    log_dir = ROOT / "data"
    log_dir.mkdir(parents=True, exist_ok=True)
    if sys.stdout is None or sys.stderr is None or "pythonw" in Path(sys.executable).name.lower():
        log = open(log_dir / "app.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log

    from .update import wait_for_old
    restarted = wait_for_old(PORT)  # True right after an update: the window is already open
    if _running():  # already running in the background - just show the window again
        open_window()
        return

    from .web import app
    server = threading.Thread(target=lambda: app.run(host="0.0.0.0", port=PORT, threaded=True,
                                                     use_reloader=False), daemon=True)
    server.start()
    for _ in range(50):
        if _running():
            break
        time.sleep(0.1)
    from .web import autostart
    autostart()  # keeps watching live streams if you left it on last time
    if not restarted and "--background" not in sys.argv:  # started with Windows: no window
        open_window()
    server.join()


def _shortcut_ps(folder, extra_args=""):
    """PowerShell that creates StreamClipper.lnk in a special folder ('Desktop' or 'Startup')."""
    pyw = Path(sys.executable).with_name("pythonw.exe")
    target = pyw if pyw.exists() else Path(sys.executable)
    launcher = ROOT / "StreamClipper.pyw"
    icon = ROOT / "clipper" / "static" / "app.ico"

    def q(p):  # quote a path for a single-quoted PowerShell string
        return "'" + str(p).replace("'", "''") + "'"

    return (
        f"$d=[Environment]::GetFolderPath('{folder}');"
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'StreamClipper.lnk'));"
        f"$s.TargetPath={q(target)};"
        f"$s.Arguments='\"' + {q(launcher)} + '\"{extra_args}';"
        f"$s.WorkingDirectory={q(ROOT)};"
        f"$s.IconLocation={q(icon)};"
        "$s.Description='StreamClipper - auto clip streams';"
        "$s.Save();"
        "Write-Output (Join-Path $d 'StreamClipper.lnk')"
    )


def set_startup(on):
    """Start StreamClipper in the background (no window) when you log in to Windows - or stop doing that."""
    if sys.platform != "win32":
        return True
    if on:
        ps = _shortcut_ps("Startup", " --background")
    else:
        ps = ("$f=Join-Path ([Environment]::GetFolderPath('Startup')) 'StreamClipper.lnk';"
              "if (Test-Path $f) { Remove-Item $f }")
    out = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                         capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
    return out.returncode == 0


def make_shortcut():
    """Create a StreamClipper icon on the desktop (Windows) that starts the app with no console."""
    if sys.platform != "win32":
        print("Desktop shortcuts are only set up automatically on Windows.\n"
              f"Elsewhere run:  python -m clipper app")
        return 1
    ps = _shortcut_ps("Desktop")
    out = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                         capture_output=True, text=True)
    if out.returncode != 0:
        print("Could not create the shortcut:\n" + out.stderr)
        return 1
    print(f"Created desktop icon: {out.stdout.strip()}")
    return 0
