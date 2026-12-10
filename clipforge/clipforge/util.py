"""Small shared helpers: subprocess wrapper, ffprobe, json io, logging."""

import json
import shutil
import subprocess
import sys
from pathlib import Path


class Problem(RuntimeError):
    """A user-facing failure with a readable message."""


# stream titles often contain emoji; never crash on a console that can't print them
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass


def say(msg, kind="info"):
    prefix = {"info": "  ", "step": "> ", "good": "+ ", "warn": "! ", "bad": "x "}[kind]
    print(f"{prefix}{msg}", flush=True, file=sys.stderr if kind == "bad" else sys.stdout)


def need(binary, fix):
    if not shutil.which(binary):
        raise Problem(f"'{binary}' was not found. {fix}")


def run(cmd, timeout=None, cwd=None):
    """Run a command; raise Problem with the tail of stderr on failure."""
    cmd = [str(c) for c in cmd]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, cwd=cwd)
    except subprocess.TimeoutExpired:
        raise Problem(f"{Path(cmd[0]).name} timed out after {timeout}s") from None
    if p.returncode != 0:
        tail = (p.stderr or p.stdout or "").strip().splitlines()[-8:]
        raise Problem(f"{Path(cmd[0]).name} failed: " + " | ".join(tail)[:900])
    return p.stdout


def probe(path):
    """width, height, fps, duration of the first video stream (zeros if none)."""
    out = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
               "stream=width,height,r_frame_rate:format=duration", "-of", "json", path])
    data = json.loads(out or "{}")
    streams = data.get("streams") or [{}]
    s = streams[0]
    num, _, den = (s.get("r_frame_rate") or "0/1").partition("/")
    fps = (float(num) / float(den or 1)) if float(den or 1) else 0.0
    return {"width": int(s.get("width") or 0), "height": int(s.get("height") or 0),
            "fps": round(fps, 3), "duration": float(data.get("format", {}).get("duration") or 0)}


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def slug(text, limit=40):
    keep = [c.lower() if c.isalnum() else "-" for c in str(text)]
    out = "".join(keep)
    while "--" in out:
        out = out.replace("--", "-")
    return out.strip("-")[:limit] or "clip"


def clock(seconds):
    s = int(round(seconds))
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def parse_clock(text):
    """'90', '1:30', '0:01:30' or '1h30m' -> seconds."""
    text = str(text).strip().lstrip("*")
    if not text:
        return None
    if text.endswith(("h", "m", "s")) and ":" not in text:
        total, num = 0.0, ""
        for ch in text:
            if ch.isdigit() or ch == ".":
                num += ch
                continue
            total += float(num or 0) * {"h": 3600, "m": 60, "s": 1}[ch]
            num = ""
        return total + float(num or 0)
    try:
        seconds = 0.0
        for part in text.split(":"):
            seconds = seconds * 60 + float(part)
        return seconds
    except ValueError:
        raise Problem(f"bad time '{text}' (use seconds, mm:ss or h:mm:ss)") from None


def parse_section(text):
    """'A-B' (either side optional) -> (start or None, end or None)."""
    if not text:
        return None, None
    a, _, b = str(text).replace(" ", "").partition("-")
    return parse_clock(a) if a else None, parse_clock(b) if b else None


def human(seconds):
    s = int(round(seconds))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m {s % 60:02d}s"
    return f"{s // 3600}h {s // 60 % 60:02d}m"
