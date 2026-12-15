"""Caption-only YouTube ingestion and local lecture summarization."""
from __future__ import annotations

import html
import logging
import re
import shutil
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from ..config import settings
from .ollama import generate_with_word_limit, word_count

logger = logging.getLogger(__name__)

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="youtube-summary")
_jobs: dict[str, dict[str, Any]] = {}
_jobs_lock = threading.Lock()
_TIMESTAMP = re.compile(
    r"(?P<start>(?:\d{2}:)?\d{2}:\d{2}\.\d{3})\s+-->\s+"
    r"(?P<end>(?:\d{2}:)?\d{2}:\d{2}\.\d{3})"
)
_TAG = re.compile(r"<[^>]+>")


def _validate_youtube_url(url: str) -> str:
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    allowed_hosts = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
    if parsed.scheme not in {"http", "https"} or host not in allowed_hosts:
        raise ValueError("Enter a valid YouTube video URL.")
    if host == "youtu.be" and not parsed.path.strip("/"):
        raise ValueError("Enter a YouTube video URL, not a channel or empty link.")
    is_watch_video = parsed.path == "/watch" and bool(parse_qs(parsed.query).get("v", [""])[0])
    if host.endswith("youtube.com") and not is_watch_video and not re.match(
        r"^/(?:shorts|embed|live)/[^/]+", parsed.path
    ):
        raise ValueError("Enter a YouTube video URL, not a channel or playlist.")
    return url.strip()


def _parse_time(value: str) -> float:
    parts = value.split(":")
    if len(parts) == 2:
        minutes, seconds = parts
        return int(minutes) * 60 + float(seconds)
    hours, minutes, seconds = parts
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _format_time(seconds: float) -> str:
    total_seconds = max(0, int(seconds))
    hours, remainder = divmod(total_seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def _read_vtt(path: Path) -> list[dict[str, Any]]:
    content = path.read_text(encoding="utf-8", errors="replace")
    lines = content.replace("\r", "").split("\n")
    cues: list[dict[str, Any]] = []
    index = 0
    while index < len(lines):
        match = _TIMESTAMP.search(lines[index])
        if not match:
            index += 1
            continue
        start = _parse_time(match.group("start"))
        end = _parse_time(match.group("end"))
        index += 1
        text_lines: list[str] = []
        while index < len(lines) and lines[index].strip():
            if _TIMESTAMP.search(lines[index]):
                break
            cleaned = html.unescape(_TAG.sub("", lines[index])).strip()
            if cleaned:
                text_lines.append(cleaned)
            index += 1
        text = " ".join(text_lines).strip()
        if text:
            if cues and cues[-1]["text"] == text and start <= cues[-1]["end"] + 0.6:
                cues[-1]["end"] = end
            else:
                cues.append({"start": start, "end": end, "text": text})
    return cues


def _caption_segments(cues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    segments: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []
    current_chars = 0
    segment_start = cues[0]["start"] if cues else 0.0
    for cue in cues:
        if current and (current_chars + len(cue["text"]) > 4500 or cue["start"] - segment_start >= 300):
            segments.append({"start": current[0]["start"], "end": current[-1]["end"], "text": " ".join(c["text"] for c in current)})
            current = []
            current_chars = 0
            segment_start = cue["start"]
        current.append(cue)
        current_chars += len(cue["text"])
    if current:
        segments.append({"start": current[0]["start"], "end": current[-1]["end"], "text": " ".join(c["text"] for c in current)})
    return segments


def _set_job(job_id: str, **changes: Any) -> None:
    with _jobs_lock:
        if job_id in _jobs:
            _jobs[job_id].update(changes)


def _summarize_job(job_id: str, url: str) -> None:
    try:
        from yt_dlp import YoutubeDL

        url = _validate_youtube_url(url)
        work_dir = settings.data_dir / "youtube" / job_id
        work_dir.mkdir(parents=True, exist_ok=True)
        options: dict[str, Any] = {
            "skip_download": True,
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": ["en.*", "en"],
            "subtitlesformat": "vtt",
            "outtmpl": str(work_dir / "%(id)s.%(ext)s"),
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
        }
        node_path = shutil.which("node")
        if node_path:
            options["js_runtimes"] = {"node": {"path": node_path}}
        _set_job(job_id, status="processing", progress=8, message="Downloading available captions")
        with YoutubeDL(options) as downloader:
            info = downloader.extract_info(url, download=True)
            if not info:
                raise ValueError("yt-dlp could not read this video.")
            info = downloader.sanitize_info(info)

        subtitle_files = sorted(work_dir.glob("*.vtt"), key=lambda path: ("-orig" in path.stem, path.name))
        if not subtitle_files:
            raise ValueError("No English captions are available for this video.")
        transcript_path = subtitle_files[0]
        cues = _read_vtt(transcript_path)
        if not cues:
            raise ValueError("The downloaded captions did not contain readable transcript text.")

        segments = _caption_segments(cues)
        segment_notes: list[str] = []
        for index, segment in enumerate(segments, start=1):
            _set_job(
                job_id,
                status="processing",
                progress=10 + int(index / len(segments) * 75),
                message=f"Summarizing lecture segment {index} of {len(segments)}",
            )
            segment_range = f"[{_format_time(segment['start'])}-{_format_time(segment['end'])}]"
            notes = generate_with_word_limit(
                source=segment["text"],
                maximum_words=word_count(segment["text"]) // 4,
                instructions=(
                    "Write structured study notes for this lecture segment. Keep its important explanations, "
                    f"definitions, examples, and equations. Include this timestamp range once: {segment_range}."
                ),
                system="You are a careful academic note-taker. Use only the supplied lecture captions.",
            )
            segment_notes.append(notes.strip())

        _set_job(job_id, progress=90, message="Organizing the lecture summary")
        transcript_words = sum(word_count(cue["text"]) for cue in cues)
        summary = generate_with_word_limit(
            source="\n\n".join(segment_notes),
            maximum_words=transcript_words // 4,
            instructions=(
                "Combine these timestamped notes into a clear study guide. Start with a short overview, "
                "organize the key ideas under readable headings, and end with a recap. Keep timestamp "
                "references beside the relevant ideas."
            ),
            system="You are an academic editor. Preserve the meaning and timestamp citations in the notes.",
        ).strip()
        summary_words = word_count(summary)
        _set_job(
            job_id,
            status="complete",
            progress=100,
            message="Lecture summary is ready",
            title=info.get("title") or "YouTube lecture",
            video_id=info.get("id"),
            duration=info.get("duration"),
            caption_language=transcript_path.stem.split(".")[-1].replace("-orig", ""),
            transcript_chars=sum(len(cue["text"]) for cue in cues),
            transcript_words=transcript_words,
            summary_words=summary_words,
            compression_factor=round(transcript_words / max(summary_words, 1), 1),
            summary=summary,
        )
    except Exception as exc:
        logger.exception("YouTube lecture processing failed for job %s", job_id)
        _set_job(job_id, status="failed", progress=0, message=str(exc))


def start_youtube_job(url: str) -> dict[str, Any]:
    """Queue caption download and summarization, returning its initial status."""
    validated_url = _validate_youtube_url(url)
    job_id = str(uuid.uuid4())
    job = {
        "job_id": job_id,
        "status": "queued",
        "progress": 0,
        "message": "Waiting to download captions",
    }
    with _jobs_lock:
        _jobs[job_id] = job
    _executor.submit(_summarize_job, job_id, validated_url)
    return dict(job)


def get_youtube_job(job_id: str) -> dict[str, Any] | None:
    """Return the current progress or completed result for a lecture job."""
    with _jobs_lock:
        job = _jobs.get(job_id)
        return dict(job) if job else None
