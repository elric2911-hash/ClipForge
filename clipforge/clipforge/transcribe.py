"""Local speech-to-text with faster-whisper, in cached 10-minute blocks so long
streams don't eat all the RAM and re-runs skip finished work."""

import os
import threading

import numpy as np

from .util import Problem, read_json, say, write_json

os.environ.setdefault("HF_HUB_VERBOSITY", "error")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")

RATE = 16000
BLOCK = 10 * 60  # seconds

_models = {}
_lock = threading.Lock()


def whisper(name):
    with _lock:
        if name not in _models:
            from faster_whisper import WhisperModel
            say(f"loading Whisper '{name}'...", "step")
            _models[name] = WhisperModel(name, device="cpu", compute_type="int8",
                                         download_root=os.path.join(
                                             os.path.expanduser("~"), ".clipforge", "models"))
        return _models[name]


def decode(path, rate=RATE, start=None, length=None):
    """Mono float32 samples from any media file (ffmpeg, in memory)."""
    cmd = ["ffmpeg", "-nostdin", "-v", "error"]
    if start:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(path)]
    if length:
        cmd += ["-t", f"{length:.3f}"]
    cmd += ["-f", "f32le", "-acodec", "pcm_f32le", "-ac", "1", "-ar", str(rate), "-"]
    import subprocess
    p = subprocess.run(cmd, capture_output=True)
    if p.returncode != 0:
        raise Problem("could not decode the audio: "
                      + p.stderr.decode("utf-8", "replace").strip()[-300:])
    return np.frombuffer(p.stdout, dtype=np.float32)


def transcribe_samples(model_name, samples, language=None, offset=0.0):
    """[{s, e, w}] word timings shifted by offset, plus the detected language."""
    segments, info = whisper(model_name).transcribe(
        samples, language=language, word_timestamps=True, vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 400},
        beam_size=1 if model_name == "tiny" else 4, condition_on_previous_text=False)
    words = []
    for seg in segments:
        for w in seg.words or []:
            text = w.word.strip()
            if text:
                words.append({"s": round(w.start + offset, 2),
                              "e": round(w.end + offset, 2), "w": text})
    return words, info.language


def transcribe_file(path, work, cfg, total=None):
    """All words of the file, cached block by block under work/blocks."""
    from .util import probe
    total = total or probe(path)["duration"]
    folder = work / "blocks"
    folder.mkdir(parents=True, exist_ok=True)
    last = int(max(0.0, total - 0.01) // BLOCK)
    words, language = [], cfg.language
    say(f"transcribing {total / 60:.0f} min of audio in {last + 1} block(s) "
        f"with Whisper '{cfg.model}'...", "step")
    for b in range(last + 1):
        start = b * BLOCK
        length = min(BLOCK, total - start)
        if length <= 1:
            continue
        cached = read_json(folder / f"{b:04d}.json")
        if not cached or cached.get("length", 0) + 1 < length:
            samples = decode(path, RATE, start, length)
            got, lang = transcribe_samples(cfg.model, samples, cfg.language, offset=start)
            cached = {"length": length, "words": got, "language": lang}
            write_json(folder / f"{b:04d}.json", cached)
            say(f"  heard block {b + 1}/{last + 1}", "info")
        words += cached["words"]
        language = language or cached.get("language")
    if not words:
        raise Problem("no speech was found in this audio")
    return words, language


def words_between(words, start, end):
    return [w for w in words if w["s"] >= start - 0.01 and w["e"] <= end + 0.01]
