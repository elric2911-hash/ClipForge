"""Turn the per-second excitement score into a handful of clean clip windows."""

import numpy as np

from .util import clock, say


def _window_mean(score, seconds=10):
    if len(score) <= seconds:
        return score
    kernel = np.ones(seconds, dtype=np.float32) / seconds
    return np.convolve(score, kernel, mode="same")


def _snap_start(words, t, limit=1.5):
    """Move the start back to a word boundary so clips don't begin mid-word."""
    best = None
    for w in words:
        if w["s"] <= t + 0.05 and t - w["s"] <= limit:
            best = w["s"]
    return best if best is not None else t


def _snap_end(words, t, limit=1.5):
    best = None
    for w in words:
        if w["e"] >= t - 0.05 and w["e"] - t <= limit:
            best = w["e"]
    return best if best is not None else t


def _hook(words, max_words):
    """A short top-of-screen hook from the clip's opening words."""
    skip = {"um", "uh", "so", "and", "like", "okay", "ok", "yeah", "you", "know", "i", "mean"}
    picked = []
    for w in words:
        text = w["w"].strip().strip(".,!?")
        if not text:
            continue
        if not picked and text.lower() in skip:
            continue
        picked.append(text)
        if len(picked) >= max_words:
            break
    hook = " ".join(picked).strip()
    return hook.upper()


def _why(score, energy_peak, chat_peak, hit_words):
    bits = []
    if energy_peak:
        bits.append("loud moment")
    if chat_peak:
        bits.append("chat reacted")
    if hit_words:
        bits.append("said: " + ", ".join(hit_words[:3]))
    return ", ".join(bits) or "high excitement"


def pick(words, score, total, cfg, keywords_curve=None):
    """Up to cfg.clips non-overlapping windows, best score first, returned in time order."""
    if not len(score):
        return []
    win = _window_mean(score, 10)
    min_len = max(5.0, cfg.min_len)
    max_len = max(min_len, cfg.max_len)
    target = min(max(cfg.target_len, min_len), max_len)

    order = np.argsort(win)[::-1]
    chosen = []
    for peak in order:
        if win[peak] <= 0.02:
            break
        if any(abs(peak - c) < cfg.min_sep for c in chosen):
            continue
        chosen.append(int(peak))
        if len(chosen) >= cfg.clips * 4:  # keep a margin, then trim by score below
            break

    picks = []
    for peak in chosen:
        start = max(0.0, peak - cfg.pre_roll)
        end = min(total, start + target)
        start = max(0.0, min(start, total - min_len))
        end = min(total, max(end, start + min_len))
        start = _snap_start(words, start)
        end = _snap_end(words, end)
        if end - start < min_len:
            end = min(total, start + min_len)
        inside = win[int(start): int(end)]
        picks.append({"peak": peak, "start": round(start, 2), "end": round(end, 2),
                      "score": round(float(inside.mean()), 4) if len(inside) else round(float(win[peak]), 4)})

    picks.sort(key=lambda p: p["score"], reverse=True)
    picks = picks[: cfg.clips]
    picks.sort(key=lambda p: p["start"])

    for i, p in enumerate(picks, 1):
        inside_words = [w for w in words if p["start"] - 0.01 <= w["s"] < p["end"]]
        chat_peak = False
        energy_peak = p["score"] > 0.25
        hits = []
        if keywords_curve is not None:
            seg = keywords_curve[int(p["start"]): int(p["end"])]
            if len(seg) and float(np.max(seg)) > 1.5:
                hit_words = []
                for w in inside_words:
                    if w["w"].lower().strip(".,!?") in {"what", "no", "way", "holy", "insane",
                                                        "crazy", "lmao", "haha", "fuck", "shit",
                                                        "clip", "clutch", "bruh", "wow"}:
                        hit_words.append(w["w"].strip(".,!?"))
                hits = hit_words
        p["duration"] = round(p["end"] - p["start"], 1)
        p["hook"] = _hook(inside_words, cfg.hook_max_words)
        p["why"] = _why(p["score"], energy_peak, chat_peak, hits)
        p["title"] = p["hook"]
        say(f"  moment {i}: {clock(p['start'])}-{clock(p['end'])} ({p['duration']:.0f}s, "
            f"score {p['score']:.2f}) {p['hook']}", "info")
    return picks


def load_or_pick(moments_path, words, score, total, cfg, keywords_curve=None):
    """Use an edited moments file when present, otherwise pick automatically."""
    from .util import read_json, write_json
    edited = read_json(moments_path)
    if edited:
        say(f"using edited moments from {moments_path}", "good")
        return edited
    picks = pick(words, score, total, cfg, keywords_curve)
    write_json(moments_path, picks)
    return picks
