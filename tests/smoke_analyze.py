"""Smoke test for the excitement analysis on a synthetic audio file."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

from clipforge import analyze  # noqa: E402
from clipforge.config import Config  # noqa: E402
from clipforge.util import run  # noqa: E402

root = Path(__file__).resolve().parent
work = root / "_smoke"
work.mkdir(exist_ok=True)
audio = work / "tone.wav"
if not audio.exists():
    # quiet tone for 10 s, very loud noise for 5 s, quiet tone again
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         "sine=frequency=300:duration=10", "-f", "lavfi", "-i",
         "anoisesrc=duration=5:amplitude=0.9", "-f", "lavfi", "-i",
         "sine=frequency=300:duration=10", "-filter_complex",
         "[0:a][1:a][2:a]concat=n=3:v=0:a=1", str(audio)])

curve = analyze.energy_curve(audio, 25.0, work)
sp = analyze.spikes(curve)
peak = int(np.argmax(sp))
print("loudest second:", peak, "spike:", round(float(sp[peak]), 1))
assert 9 <= peak <= 16, "the loud noise should be around second 10-15"

words = [{"s": 2.0, "e": 2.4, "w": "this"}, {"s": 2.5, "e": 2.9, "w": "is"},
         {"s": 3.0, "e": 3.4, "w": "INSANE"}, {"s": 3.5, "e": 3.9, "w": "no"},
         {"s": 4.0, "e": 4.3, "w": "way"}, {"s": 12.0, "e": 12.3, "w": "haha"}]
kw = analyze.keyword_curve(words, 25.0)
print("keyword peak at:", int(np.argmax(kw)), "value:", round(float(kw.max()), 2))
assert kw[3] > 1.0

rate = analyze.speech_rate(words, 25.0)
score = analyze.combine(25.0, curve, None, kw, rate, Config())
print("score peak at:", int(np.argmax(score)))
assert len(score) >= 25
print("OK")
