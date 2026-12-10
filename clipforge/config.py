"""All knobs in one place. Override per run from the CLI; persist with a JSON file."""

import json
from dataclasses import dataclass, field, fields
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets"
FONTS = ASSETS / "fonts"


@dataclass
class Config:
    # ---- output framing -------------------------------------------------------
    width: int = 1080               # 9:16 canvas width
    height: int = 1920              # 9:16 canvas height (1080x1920 = 1080p vertical)
    inner_ratio_w: int = 4          # the video itself is 4:5 inside the canvas
    inner_ratio_h: int = 5
    bg_color: str = "0x000000"      # letterbox colour (black)

    # ---- encode ---------------------------------------------------------------
    fps: int = 30
    crf: int = 20
    preset: str = "veryfast"
    audio_bitrate: str = "192k"
    loudness: float = -14.0         # LUFS, YouTube/TikTok friendly

    # ---- clip choice ----------------------------------------------------------
    clips: int = 3
    min_len: float = 15.0
    max_len: float = 45.0
    pre_roll: float = 3.0           # seconds of lead-in before a moment
    post_roll: float = 2.5          # seconds after it
    min_sep: float = 30.0           # minimum gap between two clips
    target_len: float = 30.0        # preferred length when expanding a moment

    # ---- scoring weights (analyze) ---------------------------------------------
    w_energy: float = 1.0           # loudness spikes (shouting, hype)
    w_chat: float = 0.9             # chat replay speed (YouTube)
    w_keywords: float = 0.8         # funny/angry/hype words in the transcript
    w_speech: float = 0.3           # fast speech (excitement)

    # ---- transcription --------------------------------------------------------
    model: str = "base"             # tiny | base | small | medium | large-v3
    language: str | None = None     # None = detect
    chat: bool = True              # use the YouTube chat replay as a signal

    # ---- captions / hook --------------------------------------------------------
    captions: bool = True
    hook: str = "auto"             # "auto" | "off" | literal text
    hook_max_words: int = 7
    cap_font: str = "Inter"
    hook_font: str = "Anton"

    # ---- ingest ---------------------------------------------------------------
    cookies: str | None = None      # e.g. "chrome" for age-restricted streams
    max_height: int = 1080          # source download height cap
    keep_work: bool = False
    section: str | None = None     # "A-B", e.g. "1:00:00-2:30:00"
    chunk_min: float | None = None  # process in N-minute chunks (e.g. 30)
    prefetch: bool = True          # download the next chunk while the current one renders
    refresh: bool = False         # ignore cached audio of a live stream and download again

    # ---- extra ----------------------------------------------------------------
    outdir: str = "clips"
    workdir: str = ".clipforge"
    moments: str | None = None    # an edited moments JSON to reuse

    @property
    def inner_w(self):
        return self.width

    @property
    def inner_h(self):
        return round(self.width * self.inner_ratio_h / self.inner_ratio_w) // 2 * 2

    @property
    def pad_y(self):
        return (self.height - self.inner_h) // 2

    def scale_for(self, height):
        """Config values when the user asks for a different output height."""
        f = height / 1920
        w = round(self.width * f) // 2 * 2
        return w, height

    def to_json(self):
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @classmethod
    def load(cls, path=None, **overrides):
        cfg = cls()
        if path and Path(path).exists():
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            for k, v in data.items():
                if hasattr(cfg, k):
                    setattr(cfg, k, v)
        for k, v in overrides.items():
            if v is not None and hasattr(cfg, k):
                setattr(cfg, k, v)
        return cfg
