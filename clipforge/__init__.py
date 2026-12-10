"""ClipForge - turn long streams into ready-to-post vertical clips.

Pipeline: ingest (yt-dlp) -> transcribe (Whisper) -> analyze (energy/chat/keywords)
-> select (best moments) -> render (9:16 canvas, 4:5 video, hook, captions).
"""

__version__ = "0.1.0"
