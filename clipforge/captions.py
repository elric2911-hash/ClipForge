"""Build the .ass subtitle file: the hook at the top and word-by-word captions."""

from pathlib import Path

# ASS colours are &HAABBGGRR
WHITE = "&H00FFFFFF"
BLACK = "&H00000000"
HOT = "&H0000E5FF"      # yellow (active word)
DIM = "&H00CCCCCC"      # light grey (inactive words)


def _ts(t):
    t = max(0.0, t)
    h = int(t // 3600)
    m = int(t // 60 % 60)
    s = t % 60
    return f"{h}:{m:02d}:{int(s):02d}.{int(round((s - int(s)) * 100)):02d}"


def _clean(text):
    return str(text).replace("{", "(").replace("}", ")").replace("\n", " ")


def _header(cfg):
    cap_font = cfg.cap_font
    hook_font = cfg.hook_font
    return f"""[Script Info]
Title: ClipForge
ScriptType: v4.00+
PlayResX: {cfg.width}
PlayResY: {cfg.height}
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Hook,{hook_font},92,{WHITE},{WHITE},{BLACK},{BLACK},-1,0,0,0,100,100,1,0,1,7,0,8,60,60,56,1
Style: Cap,{cap_font},74,{WHITE},{WHITE},{BLACK},{BLACK},-1,0,0,0,100,100,0,0,1,6,0,2,50,50,64,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _group(words, max_words=3, max_span=2.6):
    """Split words into caption lines: few words, short time, never a word longer than the line."""
    lines, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or w["e"] - cur[0]["s"] > max_span):
            lines.append(cur)
            cur = []
        cur.append(w)
    if cur:
        lines.append(cur)
    return lines


def build_ass(words, clip_start, clip_end, hook, cfg, path):
    """Write captions for [clip_start, clip_end] (absolute stream times) to path."""
    duration = clip_end - clip_start
    out = [_header(cfg)]
    if hook:
        out.append(f"Dialogue: 0,{_ts(0)},{_ts(duration)},Hook,,0,0,0,,"
                   f"{{\\pos({cfg.width // 2},72)\\fad(120,120)}}{_clean(hook)}")
    if cfg.captions:
        rel = []
        for w in words:
            s = max(w["s"], clip_start)
            e = min(w["e"], clip_end)
            if e - s < 0.05 or w["e"] <= clip_start or w["s"] >= clip_end:
                continue
            rel.append({"s": s - clip_start, "e": e - clip_start, "w": _clean(w["w"])})
        for line in _group(rel):
            for i, w in enumerate(line):
                t0 = w["s"] if i else max(0.0, w["s"] - 0.15)
                t1 = line[i + 1]["s"] if i + 1 < len(line) else min(duration, w["e"] + 0.45)
                if t1 <= t0:
                    continue
                parts = []
                for j, other in enumerate(line):
                    if j == i:
                        parts.append(f"{{\\c{HOT}\\fscx108\\fscy108}}{other['w']}"
                                     f"{{\\c{WHITE}\\fscx100\\fscy100}}")
                    else:
                        parts.append(f"{{\\c{DIM}}}{other['w']}")
                out.append(f"Dialogue: 1,{_ts(t0)},{_ts(t1)},Cap,,0,0,0,,{' '.join(parts)}")
    Path(path).write_text("\n".join(out) + "\n", encoding="utf-8")
    return path
