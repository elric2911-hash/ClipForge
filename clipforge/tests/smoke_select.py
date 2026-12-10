"""Smoke test for moment picking with a synthetic excitement curve."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

from clipforge import select  # noqa: E402
from clipforge.config import Config  # noqa: E402

total = 600.0
words = []
for i in range(0, 600):
    words.append({"s": float(i), "e": i + 0.8, "w": ["um", "so", "this", "is", "INSANE",
                                                    "no", "way", "haha", "bro"][i % 9]})

score = np.full(602, 0.05, dtype=np.float32)
for peak, height in ((100, 1.0), (300, 0.8), (500, 0.6), (320, 0.79)):
    score[peak - 5: peak + 5] = height

cfg = Config(clips=3, min_sep=30)
picks = select.pick(words, score, total, cfg)
assert len(picks) == 3, picks
starts = [p["start"] for p in picks]
assert starts == sorted(starts)
for a, b in zip(picks, picks[1:]):
    assert b["start"] - a["end"] >= 0, "clips overlap"
for p in picks:
    assert p["end"] - p["start"] >= cfg.min_len
    assert p["hook"], "hook should not be empty"
print("PICKS:", [(p["start"], p["end"], p["score"], p["hook"]) for p in picks])
print("OK")
