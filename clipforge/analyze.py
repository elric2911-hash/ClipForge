"""Find where a stream is worth clipping: loud moments, chat explosions, and the
words that signal a laugh, a rage, or a hype moment."""

import json
import math

import numpy as np

from .transcribe import RATE, decode
from .util import Problem, read_json, run, say, write_json

# words/phrases that usually mark a clip-worthy moment, with a weight
LEXICON = {
    # hype / surprise
    "what": 0.8, "whoa": 1.0, "woah": 1.0, "holy": 1.2, "insane": 1.4, "crazy": 1.2,
    "unbelievable": 1.4, "impossible": 1.2, "no way": 1.6, "oh my god": 1.4,
    "are you kidding": 1.4, "you're joking": 1.2, "lets go": 1.3, "let's go": 1.3,
    "clip": 0.8, "clip that": 1.6, "clipped": 1.2, "chat": 0.5, "bruh": 1.0,
    "yo": 0.5, "dude": 0.6, "bro": 0.6, "wow": 1.0, "damn": 0.7,
    # laughing
    "lmao": 1.5, "haha": 1.6, "hahaha": 1.8, "lol": 1.2, "funny": 1.0, "laugh": 1.0,
    "laughing": 1.2, "joke": 0.8, "kidding": 0.8,
    # anger / rage
    "fuck": 1.0, "fucking": 0.9, "shit": 0.9, "bullshit": 1.4, "stupid": 0.8,
    "idiot": 1.0, "trash": 0.9, "garbage": 0.9, "scam": 1.0, "cheater": 1.2,
    "lag": 0.9, "lagging": 1.0, "rage": 1.2, "angry": 1.0, "mad": 0.7, "crying": 1.0,
    # skill / reveal
    "clutch": 1.3, "ace": 1.2, "one shot": 1.0, "snipe": 1.0, "won": 1.0, "win": 0.8,
    "lost": 0.9, "defeat": 0.8, "record": 1.0, "first time": 0.9,
}

# multi-word phrases are matched against normalised text too
PHRASES = {k: v for k, v in LEXICON.items() if " " in k}
SINGLE = {k: v for k, v in LEXICON.items() if " " not in k}


def _norm(word):
    return word.lower().strip(".,!?;:\"'()[]{}")


def energy_curve(audio, total, work):
    """dB per second of the stream, cached."""
    cached = read_json(work / "energy.json")
    if cached and len(cached) >= int(total) - 60:
        return np.asarray(cached, dtype=np.float32)
    say("measuring loudness second by second...", "step")
    levels = []
    start = 0.0
    while start < total:
        length = min(600.0, total - start)
        samples = decode(audio, RATE, start, length)
        n = len(samples) // RATE
        if n:
            sec = samples[: n * RATE].reshape(n, RATE)
            db = 20 * np.log10(np.sqrt(np.mean(sec ** 2, axis=1)) + 1e-5)
            levels += db.round(1).tolist()
        start += length
    write_json(work / "energy.json", levels)
    return np.asarray(levels, dtype=np.float32)


def spikes(curve, window=120):
    """How many dB each second sits above the typical level around it (0 when quieter)."""
    v = np.asarray(curve, dtype=np.float32)
    if len(v) < 10:
        return np.zeros_like(v)
    step = 5
    coarse = v[::step]
    half = max(1, window // step // 2)
    pad = np.pad(coarse, half, mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(pad, 2 * half + 1)
    base = np.repeat(np.percentile(win, 60, axis=1), step)[: len(v)]
    return np.clip(v - base, 0, None)


def chat_speed(url, args, work, meta, cfg):
    """Chat messages per 10 s from a YouTube replay (None elsewhere)."""
    if not cfg.chat:
        return None
    if "youtube" not in str(meta.get("extractor_key", "")).lower():
        return None
    if meta.get("live_status") not in ("was_live", "post_live"):
        return None
    cached = work / "chat.json"
    if cached.exists():
        return read_json(cached)
    say("reading the chat replay (where the audience reacted)...", "step")
    try:
        run(["yt-dlp", *args, "--skip-download", "--write-subs", "--sub-langs", "live_chat",
             "-o", str(work / "chat"), url], timeout=120)
    except Problem as exc:
        say(f"chat replay skipped ({str(exc)[:80]})", "warn")
    files = sorted(work.glob("chat*.live_chat.json*"))
    counts = {}
    for f in files:
        with open(f, encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                try:
                    item = json.loads(line)["replayChatItemAction"]
                    bucket = int(item.get("videoOffsetTimeMsec", 0)) // 10000
                except (ValueError, KeyError, TypeError):
                    continue
                counts[bucket] = counts.get(bucket, 0) + len(item.get("actions") or [1])
    for f in files:
        f.unlink(missing_ok=True)
    if not counts:
        write_json(cached, None)
        return None
    rate = [0] * (max(counts) + 1)
    for k, n in counts.items():
        rate[k] = n
    write_json(cached, rate)
    say(f"chat replay: {sum(rate):,} messages", "good")
    return rate


def keyword_curve(words, total):
    """Per-second excitement from what was said, fading out over ~8 s."""
    curve = np.zeros(int(total) + 2, dtype=np.float32)
    text_words = [_norm(w["w"]) for w in words]
    for i, w in enumerate(words):
        score = SINGLE.get(text_words[i], 0.0)
        # laughter written as haha/hahaha/ahah
        tw = text_words[i]
        if len(tw) >= 4 and set(tw) <= set("aheh"):
            score = max(score, 1.5)
        two = " ".join(text_words[i:i + 2])
        score = max(score, PHRASES.get(two, 0.0))
        if not score:
            continue
        t0 = int(w["s"])
        span = int(8)
        for t in range(t0, min(len(curve), t0 + span)):
            curve[t] += score * math.exp(-(t - t0) / 4.0)
    return curve


def speech_rate(words, total, window=5):
    """Words per window, as a per-second array."""
    curve = np.zeros(int(total) + 2, dtype=np.float32)
    for w in words:
        t = int(w["s"])
        if t < len(curve):
            curve[t] += 1
    if len(curve) <= window:
        return curve
    kernel = np.ones(window, dtype=np.float32)
    return np.convolve(curve, kernel, mode="same")


def _norm01(x):
    x = np.asarray(x, dtype=np.float32)
    if len(x) == 0 or x.max() <= 0:
        return np.zeros_like(x)
    hi = np.percentile(x[x > 0], 95) if np.any(x > 0) else 1.0
    return np.clip(x / (hi + 1e-6), 0, 1.5)


def combine(total, energy, chat, keywords, rate, cfg):
    """One 0-1 excitement score per second, blending every signal that exists."""
    n = int(total) + 2
    parts, weights = [], []

    e = np.zeros(n, dtype=np.float32)
    sp = _norm01(spikes(energy))
    e[: len(sp)] = sp
    parts.append(e); weights.append(cfg.w_energy)

    if chat:
        c = np.zeros(n, dtype=np.float32)
        raw = np.repeat(np.asarray(chat, dtype=np.float32), 10)[: n]
        c[: len(raw)] = _norm01(raw)
        parts.append(c); weights.append(cfg.w_chat)

    k = np.zeros(n, dtype=np.float32)
    kk = _norm01(keywords)
    k[: len(kk)] = kk
    parts.append(k); weights.append(cfg.w_keywords)

    r = np.zeros(n, dtype=np.float32)
    rr = _norm01(rate)
    r[: len(rr)] = rr
    parts.append(r); weights.append(cfg.w_speech)

    total_w = sum(weights) or 1.0
    score = sum(p * w for p, w in zip(parts, weights)) / total_w
    # smooth a little so a single loud second doesn't dominate
    kernel = np.ones(5, dtype=np.float32) / 5
    return np.convolve(score, kernel, mode="same")
