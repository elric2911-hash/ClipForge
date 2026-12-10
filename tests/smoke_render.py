"""Smoke test: build a synthetic source video and render one clip through the real pipeline."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from clipforge import render  # noqa: E402
from clipforge.config import Config  # noqa: E402
from clipforge.util import probe, run  # noqa: E402

root = Path(__file__).resolve().parent
work = root / "_smoke"
work.mkdir(exist_ok=True)
source = work / "source.mp4"

if not source.exists():
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         "testsrc2=size=1280x720:rate=30:duration=40", "-f", "lavfi", "-i",
         "sine=frequency=440:duration=40", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-c:a", "aac", str(source)])

words = []
for i in range(30):
    words.append({"s": 6.0 + i, "e": 6.0 + i + 0.8,
                  "w": ["WOW", "NO", "WAY", "THIS", "IS", "INSANE", "BRO", "CLIP", "THAT",
                        "HAHA"][i % 10]})

cfg = Config()
out = work / "out" / "smoke.mp4"
render.render_clip(source, 0.0, 5.0, 35.0, words, "NO WAY THIS ACTUALLY WORKED", out, cfg, work)
info = probe(out)
print("OUTPUT:", info)
render.check_image(out, work / "check.jpg")
print("CHECK IMAGE:", work / "check.jpg")
