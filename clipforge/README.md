# ClipForge

Long streams in, ready-to-post vertical clips out.

Give it a link to a live stream, a VOD, or a normal YouTube video. It finds the best
moments (loud, funny, angry, hype, chat reactions), cuts them, and renders each one as
a finished vertical clip:

- **9:16 canvas** (1080x1920 by default, up to 4K vertical with `--height 2160`)
- the **video itself in 4:5**, centered, with pure black above and below
- a **hook** at the top
- **dynamic word-by-word captions** (on/off)
- levelled audio (-14 LUFS, YouTube/TikTok friendly)

Everything runs locally and free: yt-dlp for downloading, faster-whisper for speech,
ffmpeg for the edit. No API keys.

## Install

```sh
# ffmpeg first (once per machine)
# Windows:  winget install Gyan.FFmpeg
# macOS:    brew install ffmpeg
# Linux:    sudo apt install ffmpeg

git clone <this repo> && cd clipforge
python -m pip install -r requirements.txt
python -m clipforge doctor       # checks everything, prints READY
```

## Use

```sh
# find moments and render 3 clips
python -m clipforge run "https://www.youtube.com/watch?v=..."

# only find the moments (fast, no rendering)
python -m clipforge moments "https://www.youtube.com/watch?v=..."

# 5 clips of 20-40 s, no captions, your own hook
python -m clipforge run URL --clips 5 --min 20 --max 40 --no-captions --hook "HE LOST IT"

# only part of a long stream, in 30-minute pieces
python -m clipforge run URL --section "1:00:00-2:30:00" --chunk 30

# 4K vertical
python -m clipforge run URL --height 2160

# hardware encode on a laptop that has it
python -m clipforge run URL --gpu
```

Clips land in `clips/<date>/<creator>__<title>/`, together with `POSTING.md`
(hook and source time per clip) and `checks/*.jpg` (a frame from each clip).

### Useful flags

| flag | meaning |
|---|---|
| `--clips N` | how many clips (default 3) |
| `--min` / `--max` | clip length limits in seconds (15 / 45) |
| `--target` | preferred length (30) |
| `--height` | output height: 1080 (default), 1440, 1920, 2160 |
| `--captions` / `--no-captions` | word-by-word captions (default on) |
| `--hook` | `auto` (default), `off`, or your own text |
| `--model` | Whisper size: tiny, base (default), small, medium |
| `--language` | spoken language, default auto-detect |
| `--cookies` | browser cookies for age-restricted videos, e.g. `chrome` |
| `--gpu` | try Intel/NVIDIA/AMD hardware encoding |
| `--section A-B` | only that part, e.g. `1:00:00-2:30:00` (live streams, VODs, normal videos) |
| `--chunk N` | process in N-minute pieces; the next piece downloads while this one renders |
| `--no-prefetch` | download pieces one at a time instead of in parallel |
| `--no-chat` | ignore the YouTube chat replay |
| `--refresh` | live streams: ignore cached audio and download the backlog again |
| `--moments FILE` | reuse/edit picked moments (`moments` command writes one) |

### Long streams

`--section` and `--chunk` keep the memory and disk cost flat no matter how long the
stream is:

- each piece gets its own folder with its own cached transcript and moments
  (`<work>/chunks/<start seconds>/`), so a re-run resumes where it stopped,
- the next piece's audio downloads in a background worker while the current piece is
  transcribed and rendered,
- progress is written to `<work>/progress.json` after every piece.

For a live stream the backlog audio is downloaded once and cut into pieces locally
(pass `--refresh` to fetch new backlog); for a VOD or a normal video every piece is
downloaded as its own section, so the next piece downloads while the current one is
being transcribed and rendered.

Want to change the picks? Run `moments`, edit the JSON it saves, then `run --moments that.json`.

## Run it from your phone (free)

GitHub Actions does the heavy work; your phone only sends the link:

1. Push this repo to GitHub (public = unlimited free minutes, private = 2000/month).
2. On your phone, open the repo in the GitHub app -> **Actions** -> **Make clips**
   -> **Run workflow**, paste the stream URL, choose clips/length/captions.
3. When it finishes, download the `clips` artifact (zip with the MP4s and POSTING.md).

The same workflow file (`.github/workflows/clip.yml`) also works from your laptop with
`gh workflow run clip.yml -f url=...`.

## How moments are found

Every second gets an excitement score from signals that exist for that stream:

- **loudness spikes** - shouting, laughing, hype (always available)
- **chat replay speed** - how fast the audience reacted (YouTube replays)
- **words** - a lexicon of laughter, rage, surprise, skill ("no way", "haha", "clip that"...)
- **speech rate** - fast talking usually means excitement

The strongest non-overlapping windows win, snapped to word boundaries, and each clip
gets a hook taken from its opening words.

## Old CPUs

Very old Intel/AMD chips can crash inside ctranslate2 or onnxruntime while Whisper
loads. If that happens:

```sh
python -m pip install "ctranslate2==4.5.0" "onnxruntime==1.20.1" "setuptools<81"
```

## Limits

- One continuous source per run (a stream, a VOD, a video).
- 16:9 sources are cropped to 4:5 (center). Vertical/square sources are handled too.
- Chat reactions need a YouTube replay; Twitch/Kick still work with the other signals.
