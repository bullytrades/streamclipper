"""Follow the person: for IRL TikTok clips, keep the streamer's face in the 9:16 frame as they move.

Faces are found a few times a second (OpenCV, on the computer itself), the path is smoothed so the
camera glides instead of jumping, and ffmpeg's crop is steered along it. When there's no steady face
(the camera points away from the streamer, a crowd...) it returns None and the normal layout is used.
"""
import subprocess

import numpy as np

SAMPLE_FPS = 3
W = 480  # frames are looked at this small - enough to find a face, and fast


def available():
    try:
        import cv2  # noqa: F401
        return True
    except ImportError:
        return False


def _size(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.strip()
    try:
        w, h = (int(x) for x in out.split(",")[:2])
        return w, h
    except ValueError:
        return 0, 0


def face_path(path):
    """[(seconds, face centre x as 0..1)] smoothed, or None if no steady face."""
    import cv2
    w, h = _size(path)
    if not w or h >= w:  # already vertical: nothing to follow
        return None
    hh = int(round(h * W / w / 2) * 2)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"fps={SAMPLE_FPS},scale={W}:{hh},format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    frames = np.frombuffer(raw, np.uint8)
    n = len(frames) // (W * hh)
    if n < 3:
        return None
    frames = frames[: n * W * hh].reshape(n, hh, W)
    finder = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    xs, last = [], None
    for f in frames:
        faces = finder.detectMultiScale(f, scaleFactor=1.15, minNeighbors=5, minSize=(W // 24, W // 24))
        if len(faces):
            # the biggest face, but stick with the one near where we were (no hopping between people)
            def pick(r):
                cx = (r[0] + r[2] / 2) / W
                return r[2] * r[3] * (1.0 if last is None else max(0.2, 1 - abs(cx - last) * 2))
            x, y, fw, fh = max(faces, key=pick)
            last = (x + fw / 2) / W
            xs.append(last)
        else:
            xs.append(np.nan)
    xs = np.array(xs)
    if np.mean(~np.isnan(xs)) < 0.35:  # face only now and then: don't guess
        return None
    t = np.arange(n) / SAMPLE_FPS
    ok = ~np.isnan(xs)
    xs = np.interp(t, t[ok], xs[ok])  # fill the gaps between sightings
    k = 5  # median then moving average: ignore one-off mistakes, glide smoothly
    pad = np.pad(xs, k // 2, mode="edge")
    xs = np.median(np.lib.stride_tricks.sliding_window_view(pad, k), axis=1)
    pad = np.pad(xs, 3, mode="edge")
    xs = np.convolve(pad, np.ones(7) / 7, mode="valid")
    return list(zip(t.tolist(), xs.tolist()))


def write_commands(path_points, src_w, src_h, out_file, out_w=1080, out_h=1920):
    """An ffmpeg sendcmd file steering crop@follow along the face path. Returns the crop filter text."""
    scaled_w = int(round(src_w * out_h / src_h / 2) * 2)
    span = max(0, scaled_w - out_w)

    def x_at(cx):
        return int(min(span, max(0, cx * scaled_w - out_w / 2)))
    lines, prev = [], None
    pts = path_points
    for i in range(int(pts[-1][0] * 10) + 1):  # 10 steps a second, eased between samples
        t = i / 10
        cx = float(np.interp(t, [p[0] for p in pts], [p[1] for p in pts]))
        x = x_at(cx)
        if x != prev:
            lines.append(f"{t:.1f} crop@follow x {x};")
            prev = x
    out_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    first = x_at(pts[0][1])
    return (f"[0:v]scale={scaled_w}:{out_h},sendcmd=f={out_file.name},"
            f"crop@follow={out_w}:{out_h}:{first}:0,setsar=1")
