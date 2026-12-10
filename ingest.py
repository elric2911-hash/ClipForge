"""Fetch things: stream metadata, audio, and short video slices (never the whole video)."""

import shutil
from pathlib import Path

from .util import Problem, need, probe, read_json, run, say, write_json

META_KEYS = ("id", "title", "channel", "uploader", "duration", "view_count", "live_status",
             "is_live", "was_live", "webpage_url", "extractor_key", "upload_date")


def ytdlp_args(url, cookies=None):
    args = ["--no-playlist", "--no-warnings"]
    if "youtu" in url and not shutil.which("deno"):
        for runtime in ("node", "bun"):
            path = shutil.which(runtime)
            if path:
                args += ["--js-runtimes", f"{runtime}:{path}"]
                break
    if cookies:
        # a cookies.txt file (runner) or a browser name (local machine)
        if Path(cookies).is_file() or cookies.lower().endswith((".txt", ".json")):
            args += ["--cookies", cookies]
        else:
            args += ["--cookies-from-browser", cookies]
    return args


def metadata(url, work, args, refresh=False):
    cached = work / "meta.json"
    meta = read_json(cached)
    if meta and not refresh:
        return meta
    need("yt-dlp", "Install it with: python -m pip install yt-dlp")
    import json
    try:
        full = json.loads(run(["yt-dlp", "-J", *args, url], timeout=240))
    except Problem as exc:
        raise _friendly(exc, url) from None
    meta = {k: full.get(k) for k in META_KEYS}
    meta["name"] = meta.get("channel") or meta.get("uploader") or "creator"
    write_json(cached, meta)
    return meta


def _finished(folder, stem):
    return [p for p in folder.glob(stem + ".*")
            if not p.name.endswith((".part", ".ytdl", ".json", ".tmp")) and ".part-" not in p.name]


def audio(url, work, args, live=False, reuse_live=False):
    """The stream's full audio track, cached between runs."""
    have = _finished(work, "audio")
    if have and (not live or reuse_live):
        say(f"reusing downloaded audio ({have[0].stat().st_size / 1e6:.0f} MB)", "good")
        return have[0]
    for old in work.glob("audio.*"):
        old.unlink(missing_ok=True)
    say("downloading the audio track...", "step")
    extra = ["--live-from-start"] if live and "youtu" in url else []
    try:
        run(["yt-dlp", *args, *extra, "-f", "ba/b", "-N", "4",
             "-o", str(work / "audio.%(ext)s"), url], timeout=4 * 3600)
    except Problem as exc:
        raise _friendly(exc, url) from None
    have = _finished(work, "audio")
    if not have:
        raise Problem("the download finished but no audio file appeared")
    say(f"audio ready ({have[0].stat().st_size / 1e6:.0f} MB)", "good")
    return have[0]


def audio_section(url, args, folder, start, end, live=False):
    """Audio only for [start, end), cached in folder. This is what makes chunked runs cheap:
    a 30-minute piece of a 6-hour stream costs a fraction of the whole download."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    have = _finished(folder, "audio")
    if have:
        return have[0]
    say(f"downloading audio {start / 60:.0f}-{end / 60:.0f} min...", "step")
    extra = ["--live-from-start"] if live and "youtu" in url else []
    try:
        run(["yt-dlp", *args, *extra, "-f", "ba/b", "-N", "4",
             "--download-sections", f"*{max(0, start):.2f}-{end:.2f}",
             "-o", str(folder / "audio.%(ext)s"), url], timeout=4 * 3600)
    except Problem as exc:
        raise _friendly(exc, url) from None
    have = _finished(folder, "audio")
    if not have:
        raise Problem("the download finished but no audio file appeared")
    say(f"audio chunk ready ({have[0].stat().st_size / 1e6:.0f} MB)", "good")
    return have[0]


def video_slice(url, args, start, end, dest, max_height, live=False):
    """Only [start, end] of the video, as an mp4, frame-accurate at the edges."""
    if dest.exists() and dest.stat().st_size > 50_000:
        return dest
    for old in dest.parent.glob(dest.stem + ".*"):
        old.unlink(missing_ok=True)
    fmt = (f"bv*[height<={max_height}][vcodec^=avc1]+ba/bv*[height<={max_height}]+ba/"
           f"b[height<={max_height}]/bv*+ba/b")
    extra = ["--live-from-start"] if live and "youtu" in url else []
    try:
        run(["yt-dlp", *args, *extra, "-f", fmt, "--merge-output-format", "mp4",
             "--download-sections", f"*{max(0, start):.2f}-{end:.2f}",
             "--force-keyframes-at-cuts",
             "-o", str(dest.with_suffix(".%(ext)s")), url], timeout=1800)
    except Problem as exc:
        raise _friendly(exc, url) from None
    got = _finished(dest.parent, dest.stem)
    if not got:
        raise Problem(f"no video came back for {start:.0f}-{end:.0f}s")
    if got[0] != dest:
        got[0].replace(dest)
    return dest


def _friendly(exc, url):
    text = str(exc)
    low = text.lower()
    if "confirm your age" in low or "sign in to confirm" in low or "age-restricted" in low:
        return Problem("YouTube needs a login for this video. Run again with --cookies chrome "
                       "(or the browser you are signed in with).")
    if "not a bot" in low:
        return Problem("YouTube is asking to confirm you're not a bot. Try --cookies chrome, "
                       "or wait a while.")
    if "subscriber" in low or "sub-only" in low or "only available to" in low:
        return Problem("This VOD is subscriber-only. Use --cookies <browser> from an account "
                       "that can watch it.")
    if "kick" in url and ("403" in text or "forbidden" in low):
        return Problem("Kick blocked the download. Try --cookies chrome.")
    return exc if isinstance(exc, Problem) else Problem(text)
