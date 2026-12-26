"""StreamClipper - automatic highlight clipping for Twitch, TikTok and Kick."""
import subprocess
import sys


def _hide_windows(sp, flag):
    """Windows: the PC app runs without a console, so every helper program it starts (ffmpeg,
    ffprobe, deno…) would flash its own black window on screen. Start them hidden unless the
    caller asked for something else."""
    if getattr(sp.Popen, "_sc_hidden", False):
        return
    original = sp.Popen.__init__

    def __init__(self, *args, **kwargs):
        if len(args) < 14 and not kwargs.get("creationflags"):
            kwargs["creationflags"] = flag
        original(self, *args, **kwargs)
    sp.Popen.__init__ = __init__
    sp.Popen._sc_hidden = True


if sys.platform == "win32":
    _hide_windows(subprocess, subprocess.CREATE_NO_WINDOW)
