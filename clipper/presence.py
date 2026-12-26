"""Is the StreamClipper window open? The page asks /status every few seconds while it's open.

PC app rule: clipping and recording only happen while the window is open. With the window
closed (StreamClipper still running in the background, e.g. started with Windows) live
watching is paused and the 🚨 alarm only sends a Windows notification - nothing is clipped.
"""
import threading
import time

OPEN_SECONDS = 75          # no page request for this long = the window is closed
CLOSED_GRACE = 60          # …and it has to stay closed this much longer before anything pauses
_last = {"t": 0.0}
STATE = {"paused": False, "open": False}
_lock = threading.Lock()


def seen():
    _last["t"] = time.time()


def window_open():
    return time.time() - _last["t"] < OPEN_SECONDS


def notify(title, text):
    """A Windows notification (bottom-right of the screen). Quietly does nothing elsewhere."""
    import os
    import subprocess
    import sys
    if sys.platform != "win32":
        return False
    ps = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
          "$x = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
          "$t = $x.GetElementsByTagName('text');"
          "$t.Item(0).AppendChild($x.CreateTextNode($env:SC_TITLE)) > $null;"
          "$t.Item(1).AppendChild($x.CreateTextNode($env:SC_TEXT)) > $null;"
          "$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe';"
          "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($x))")
    env = {**os.environ, "SC_TITLE": str(title)[:120], "SC_TEXT": str(text)[:240]}  # (text passed safely, not in the script)
    try:
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], env=env,
                       capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return True
    except Exception:  # noqa: BLE001
        return False


def supervise(live, log=print, on_open=None):
    """Pause live watching while the window is closed; start it again when it opens."""
    from . import store
    closed_since = None
    while True:
        time.sleep(15)
        is_open = window_open()
        was_open, STATE["open"] = STATE["open"], is_open
        if is_open:
            closed_since = None
            if not was_open and on_open:
                threading.Thread(target=on_open, daemon=True).start()
            if STATE["paused"]:
                STATE["paused"] = False
                if store.load().get("live_on") and not live.running:
                    log("▶ StreamClipper is open - live watching is on")
                    live.start(log=log)
            continue
        closed_since = closed_since or time.time()
        if time.time() - closed_since < CLOSED_GRACE:  # (a reload / quick close is not "closed")
            continue
        busy = live.running or any(w.is_alive() for w, _ in live.extra.values())
        if busy and not STATE["paused"]:
            STATE["paused"] = True
            log("⏸ The StreamClipper window is closed - live watching paused, nothing new gets clipped. "
                "It starts again when you open StreamClipper.")
            for key in list(live.extra):
                live.end_boost(*key)
            if live.running:
                live.stop()  # (finishes the clips of what was already recorded)
        elif not busy and store.load().get("live_on"):
            STATE["paused"] = True  # e.g. started with Windows: wait for the window
