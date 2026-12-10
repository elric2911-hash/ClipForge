"""Everything that happens to one stream, start to finish.

Long sources are processed in pieces: `--section` picks the part, `--chunk 30`
splits it into 30-minute pieces. Each piece is transcribed, analyzed and rendered
on its own (cached, resumable), while the next piece downloads in the background.
"""

import datetime
import hashlib
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import analyze, ingest, render, select, transcribe
from .util import (Problem, clock, human, parse_section, probe, run as shell, say,
                   slug, write_json)


def work_dir(url, base):
    key = hashlib.sha1(url.strip().encode()).hexdigest()[:10]
    tail = slug(url.split("://")[-1], 40)
    path = Path(base) / f"{tail}_{key}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def chunk_dir(work, start, end):
    path = work / "chunks" / f"{int(start):06d}_{int(end):06d}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _bounds(cfg, total):
    lo, hi = parse_section(cfg.section)
    lo = max(0.0, lo or 0.0)
    hi = min(total, hi if hi is not None else total)
    if hi - lo < 60:
        raise Problem(f"nothing to do: {clock(lo)}-{clock(hi)} is under a minute")
    return lo, hi


def _pieces(lo, hi, chunk_seconds):
    if not chunk_seconds:
        return [(lo, hi)]
    out, a = [], lo
    while a < hi - 1:
        b = min(hi, a + chunk_seconds)
        out.append((a, b))
        a = b
    return out


def _total_for(meta, work, cfg, live):
    """Source length. Live streams have no duration in metadata, so estimate."""
    if not live:
        return float(meta.get("duration") or 0) or None
    cached = ingest._finished(work, "audio")
    if cached:
        return probe(cached[0])["duration"]
    _, sec_hi = parse_section(cfg.section)
    if sec_hi:
        return sec_hi
    ts = meta.get("release_timestamp") or meta.get("timestamp")
    if ts:
        return max(0.0, time.time() - float(ts))
    return None


def _cut_audio(source, dest_folder, start, length):
    """A piece of an already-downloaded audio file, as its own file."""
    have = ingest._finished(dest_folder, "audio")
    if have and probe(have[0])["duration"] >= length - 5:
        return have[0]
    for old in have:
        old.unlink(missing_ok=True)
    dest = dest_folder / "audio.m4a"
    try:
        shell(["ffmpeg", "-y", "-v", "error", "-nostdin", "-ss", f"{start:.3f}",
               "-t", f"{length:.3f}", "-i", str(source), "-vn", "-c:a", "copy", str(dest)])
    except Problem:
        shell(["ffmpeg", "-y", "-v", "error", "-nostdin", "-ss", f"{start:.3f}",
               "-t", f"{length:.3f}", "-i", str(source), "-vn", "-c:a", "aac",
               "-b:a", "128k", str(dest)])
    return dest


def _ensure_audio(url, args, work, a, b, live, local_source):
    """The audio for [a, b): cut from a local file when it covers the range, else download."""
    folder = chunk_dir(work, a, b)
    if local_source:
        have = probe(local_source)["duration"]
        if b <= have + 1:
            return _cut_audio(local_source, folder, a, b - a)
    audio = ingest.audio_section(url, args, folder, a, b, live=live)
    if probe(audio)["duration"] < (b - a) - 5:
        # an incomplete section (bad cache or a stream that ended early): fetch once more
        audio.unlink(missing_ok=True)
        audio = ingest.audio_section(url, args, folder, a, b, live=live)
    return audio


def _process_chunk(url, args, work, folder, a, b, meta, cfg, gpu, dry_run,
                   chat, counter):
    """One piece: transcribe, score, pick, render. Times inside are chunk-local;
    everything written out is stream-global (offset a)."""
    audio = ingest._finished(folder, "audio")[0]
    length = min(b - a, probe(audio)["duration"] or (b - a))
    say(f"--- piece {clock(a)}-{clock(a + length)} ({length / 60:.0f} min) ---", "good")

    words, language = transcribe.transcribe_file(audio, folder, cfg, length)
    energy = analyze.energy_curve(audio, length, folder)
    chat_part = None
    if chat:
        i = int(a // 10)
        chat_part = chat[i: i + int(length // 10) + 2]
    keywords = analyze.keyword_curve(words, length)
    rate = analyze.speech_rate(words, length)
    score = analyze.combine(length, energy, chat_part, keywords, rate, cfg)

    moments_path = Path(cfg.moments) if cfg.moments else folder / "moments.json"
    picks = select.load_or_pick(moments_path, words, score, length, cfg, keywords)
    if not picks:
        say("nothing strong enough in this piece", "warn")
        return [], counter
    if dry_run:
        return [], counter

    words_global = [{"s": w["s"] + a, "e": w["e"] + a, "w": w["w"]} for w in words]
    slices = folder / "slices"
    made = []
    for pick in picks:
        start, end = pick["start"] + a, pick["end"] + a
        fetch_start = max(0.0, start - 2.0)
        fetch_end = end + 2.0
        hook = "" if cfg.hook == "off" else (pick.get("hook") if cfg.hook == "auto"
                                            else cfg.hook) or ""
        name = f"{counter:02d}_{slug(pick.get('hook') or 'clip', 48)}.mp4"
        try:
            source = ingest.video_slice(url, args, fetch_start, fetch_end,
                                        slices / f"{counter:02d}.src.mp4", cfg.max_height,
                                        live=cfg._live)
            clip = render.render_clip(source, fetch_start, start, end, words_global, hook,
                                      Path(cfg.outdir) / name, cfg, work, gpu=gpu)
            render.check_image(clip, Path(cfg.outdir) / "checks" / (clip.stem + ".jpg"))
            made.append({**pick, "start": round(start, 2), "end": round(end, 2),
                         "hook": hook or pick.get("hook"), "file": clip.name})
            counter += 1
        except Exception as exc:  # noqa: BLE001 - one bad clip must not stop the rest
            say(f"clip {counter} failed: {str(exc)[:300]}", "bad")
    return made, counter


def run(url, cfg, gpu=False, dry_run=False):
    work = work_dir(url, cfg.workdir)
    args = ingest.ytdlp_args(url, cfg.cookies)

    meta = ingest.metadata(url, work, args)
    say(f"{meta['name']}: {meta['title'][:70]}", "good")
    live = meta.get("live_status") == "is_live"
    cfg._live = live
    if live:
        say("this stream is live: working on what has been streamed so far", "warn")

    total = _total_for(meta, work, cfg, live)
    local_source = None
    if live:
        # live section downloads are unreliable; the backlog downloads fast, then
        # we cut pieces from it locally
        local_source = ingest.audio(url, work, args, live=True, reuse_live=not cfg.refresh)
        total = probe(local_source)["duration"]
    if not total:
        raise Problem("could not tell how long this video is")

    lo, hi = _bounds(cfg, total)
    say(f"source is {human(total)} long, working on {clock(lo)}-{clock(hi)}", "info")
    pieces = [(lo, hi)] if cfg.moments else _pieces(lo, hi, (cfg.chunk_min or 0) * 60)
    if len(pieces) > 1:
        say(f"{len(pieces)} piece(s) of ~{cfg.chunk_min:.0f} min"
            + (", next piece downloads while this one renders" if cfg.prefetch else ""), "info")

    chat = analyze.chat_speed(url, args, work, meta, cfg)
    made, counter = [], 1
    with ThreadPoolExecutor(max_workers=1) as pool:
        futures = {}
        for i, (a, b) in enumerate(pieces):
            if cfg.prefetch and i + 1 < len(pieces):
                na, nb = pieces[i + 1]
                futures.setdefault(i + 1, pool.submit(_ensure_audio, url, args, work,
                                                      na, nb, live, local_source))
            if i in futures:
                audio = futures.pop(i).result()
            else:
                audio = _ensure_audio(url, args, work, a, b, live, local_source)
            chunk_made, counter = _process_chunk(url, args, work, chunk_dir(work, a, b), a, b,
                                                 meta, cfg, gpu, dry_run, chat, counter)
            made += chunk_made
            write_json(work / "progress.json",
                       {"done_until": b, "at": datetime.datetime.now().isoformat()})

    if dry_run:
        say("dry run: moments are in each piece folder under " + str(work), "good")
        return {"work": str(work)}

    _posting_sheet(Path(cfg.outdir), meta, made, total)
    write_json(Path(cfg.outdir) / "clips.json", {"source": meta, "clips": made})
    say(f"{len(made)} clip(s) in {cfg.outdir}", "good")
    return {"outdir": cfg.outdir, "clips": made}


def _posting_sheet(outdir, meta, clips, total):
    outdir.mkdir(parents=True, exist_ok=True)
    lines = [f"# {meta['name']}: {meta['title']}", "",
             f"Source: {meta.get('webpage_url') or ''}  ",
             f"From: {total / 60:.0f} min of stream", ""]
    for c in clips:
        lines += [f"## {c['file']}", "",
                  f"**Hook:** {c.get('hook') or ''}  ",
                  f"{c.get('duration', 0):.0f}s · score {c.get('score')} · from "
                  f"{clock(c['start'])} · {c.get('why') or ''}", "",
                  "---", ""]
    (outdir / "POSTING.md").write_text("\n".join(lines), encoding="utf-8")
