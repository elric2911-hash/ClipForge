"""Assemble one clip with ffmpeg: 4:5 video on a 9:16 black canvas, hook on top,
captions burned in, audio levelled."""

import shutil
import subprocess
from pathlib import Path

from . import captions
from .config import FONTS
from .util import Problem, probe, run, say


def encoder(cfg, gpu=False):
    """libx264, or a hardware encoder that actually works on this machine."""
    if not gpu:
        return ["-c:v", "libx264", "-crf", str(cfg.crf), "-preset", cfg.preset,
                "-profile:v", "high", "-pix_fmt", "yuv420p"]
    for enc in ("h264_qsv", "h264_amf", "h264_nvenc", "h264_videotoolbox"):
        test = ["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i",
                "color=c=black:s=256x256:d=0.2", "-c:v", enc, "-f", "null", "-"]
        if subprocess.run(test, capture_output=True).returncode == 0:
            say(f"using hardware encoder {enc}", "good")
            return ["-c:v", enc, "-global_quality", "24", "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-crf", str(cfg.crf), "-preset", cfg.preset,
            "-profile:v", "high", "-pix_fmt", "yuv420p"]


def _fonts(work):
    """Copy the bundled fonts next to the render so libass can find them by name."""
    dest = work / "fonts"
    dest.mkdir(exist_ok=True)
    for f in FONTS.glob("*.ttf"):
        target = dest / f.name
        if not target.exists() or target.stat().st_size != f.stat().st_size:
            shutil.copy2(f, target)
    return dest


def render_clip(source, fetch_start, clip_start, clip_end, words, hook, out_path, cfg,
                work, gpu=False):
    """source: downloaded slice starting at fetch_start (with a little padding)."""
    length = clip_end - clip_start
    offset = max(0.0, clip_start - fetch_start)
    info = probe(source)
    if not info["width"]:
        raise Problem("the downloaded video has no picture")

    _fonts(work)
    ass_name = f"{Path(out_path).stem}.ass"
    captions.build_ass(words, clip_start, clip_end, hook, cfg, work / ass_name)

    inner_w, inner_h, pad_y = cfg.inner_w, cfg.inner_h, cfg.pad_y
    graph = (
        f"[0:v]fps={cfg.fps},"
        f"scale={inner_w}:{inner_h}:force_original_aspect_ratio=increase,"
        f"crop={inner_w}:{inner_h},setsar=1[inner];"
        f"[inner]pad={cfg.width}:{cfg.height}:0:{pad_y}:color={cfg.bg_color}[canvas];"
        f"[canvas]ass={ass_name}:fontsdir=fonts[v];"
    )
    if cfg.loudness is not None:
        graph += f"[0:a]loudnorm=I={cfg.loudness}:TP=-1.5:LRA=11,aresample=48000[a]"
    else:
        graph += "[0:a]aresample=48000[a]"

    out_name = Path(out_path).name
    cmd = ["ffmpeg", "-y", "-v", "error", "-nostdin",
           "-ss", f"{offset:.3f}", "-t", f"{length:.3f}", "-i", str(source.resolve()),
           "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
           *encoder(cfg, gpu), "-r", str(cfg.fps),
           "-c:a", "aac", "-b:a", cfg.audio_bitrate, "-movflags", "+faststart", out_name]
    run(cmd, timeout=3600, cwd=str(work))
    produced = work / out_name
    if not produced.exists():
        raise Problem("ffmpeg finished but the clip file is missing")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    produced.replace(out_path)
    say(f"  saved {out_path.name} ({length:.0f}s)", "good")
    return out_path


def check_image(clip, dest):
    """A single frame from the middle, for a quick look."""
    from .util import run as _run
    dest.parent.mkdir(parents=True, exist_ok=True)
    _run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-ss", "0.5", "-i", str(clip),
          "-frames:v", "1", "-vf", "scale=540:-2", str(dest)])
    return dest
