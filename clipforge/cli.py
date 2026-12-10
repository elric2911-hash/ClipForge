"""Command line: clipforge run URL ... | clipforge moments URL | clipforge doctor"""

import argparse
import shutil
import sys

from . import __version__
from .config import Config
from .pipeline import run
from .util import Problem, say


def _common(p):
    p.add_argument("url", help="stream or video URL (YouTube, Twitch, Kick, ...)")
    p.add_argument("--clips", type=int, help="how many clips (default 3)")
    p.add_argument("--min", dest="min_len", type=float, help="minimum clip seconds (15)")
    p.add_argument("--max", dest="max_len", type=float, help="maximum clip seconds (45)")
    p.add_argument("--target", dest="target_len", type=float, help="preferred clip seconds (30)")
    p.add_argument("--height", type=int, choices=[1080, 1440, 1920, 2160],
                   help="output height: 1080 (default) up to 2160 = 4K vertical")
    p.add_argument("--captions", dest="captions", action="store_true", default=None,
                   help="burn word-by-word captions (default on)")
    p.add_argument("--no-captions", dest="captions", action="store_false",
                   help="no captions, hook only")
    p.add_argument("--hook", help="'auto' (default), 'off', or your own hook text")
    p.add_argument("--model", help="Whisper size: tiny, base, small, medium (default base)")
    p.add_argument("--language", help="spoken language code, e.g. en, hi (default detect)")
    p.add_argument("--no-chat", dest="chat", action="store_false", default=None,
                   help="ignore the YouTube chat replay")
    p.add_argument("--cookies", help="browser for yt-dlp cookies, e.g. chrome")
    p.add_argument("--gpu", action="store_true", help="try hardware video encoding")
    p.add_argument("--section", help="only this part, e.g. '1:00:00-2:30:00' "
                                    "(works on live streams, VODs and normal videos)")
    p.add_argument("--chunk", dest="chunk_min", type=float,
                   help="process in N-minute pieces (e.g. 30); the next piece downloads "
                        "while the current one renders")
    p.add_argument("--no-prefetch", dest="prefetch", action="store_false", default=None,
                   help="do not download the next piece in parallel")
    p.add_argument("--refresh", action="store_true", default=None,
                   help="for live streams: ignore the cached audio and download the "
                        "stream backlog again")
    p.add_argument("--outdir", help="where clips go (default ./clips)")
    p.add_argument("--config", help="JSON file with config overrides")
    p.add_argument("--moments", help="use/edit this moments JSON instead of the auto picks")


def build_parser():
    ap = argparse.ArgumentParser(
        prog="clipforge",
        description="Turn long streams into vertical clips: best moments, 9:16 canvas, "
                    "4:5 video, hook, dynamic captions.")
    ap.add_argument("--version", action="version", version=f"clipforge {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="find moments and render the clips")
    _common(p_run)

    p_mom = sub.add_parser("moments", help="only find the best moments (no render)")
    _common(p_mom)

    sub.add_parser("doctor", help="check that this machine has what the tool needs")
    return ap


def _config(opts):
    cfg = Config.load(getattr(opts, "config", None), **{
        k: getattr(opts, k) for k in ("clips", "min_len", "max_len", "target_len", "captions",
                                     "hook", "model", "language", "cookies", "outdir",
                                     "moments", "section", "chunk_min", "prefetch", "chat",
                                     "refresh")
        if getattr(opts, k, None) is not None})
    if getattr(opts, "height", None):
        cfg.width, cfg.height = cfg.scale_for(opts.height)
    return cfg


def doctor():
    rows = []
    for tool, fix in (("ffmpeg", "winget install Gyan.FFmpeg (Windows) / brew install ffmpeg (mac)"),
                      ("ffprobe", "comes with ffmpeg"), ("yt-dlp", "python -m pip install yt-dlp")):
        rows.append((tool, bool(shutil.which(tool)), fix))
    try:
        import faster_whisper  # noqa: F401
        rows.append(("faster-whisper", True, ""))
    except ImportError:
        rows.append(("faster-whisper", False, "python -m pip install faster-whisper"))
    try:
        import numpy  # noqa: F401
        rows.append(("numpy", True, ""))
    except ImportError:
        rows.append(("numpy", False, "python -m pip install numpy"))
    ok = True
    for name, found, fix in rows:
        print(f"  {'ok ' if found else 'MISSING'}  {name}" + ("" if found else f"   fix: {fix}"))
        ok &= found
    if not (shutil.which("deno") or shutil.which("node")):
        print("  note   no deno/node - YouTube downloads may need a JS runtime")
    print("READY" if ok else "install the MISSING items and run again")
    return ok


def main(argv=None):
    opts = build_parser().parse_args(argv)
    try:
        if opts.command == "doctor":
            sys.exit(0 if doctor() else 1)
        cfg = _config(opts)
        run(opts.url, cfg, gpu=opts.gpu, dry_run=opts.command == "moments")
    except Problem as exc:
        say(str(exc), "bad")
        sys.exit(1)
    except KeyboardInterrupt:
        say("stopped", "warn")
        sys.exit(130)


if __name__ == "__main__":
    main()
