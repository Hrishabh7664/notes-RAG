"""Caption-only YouTube ingestion and local lecture summarization."""
from __future__ import annotations

import html
import logging
import re
import shutil
import subprocess
import threading
import uuid
import json
import xml.etree.ElementTree as ET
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
    r"(?P<start>(?:\d{2}:)?\d{2}:\d{2}(?:[.,]\d+)?)\s+-->\s+"
    r"(?P<end>(?:\d{2}:)?\d{2}:\d{2}(?:[.,]\d+)?)"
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
    value = value.replace(",", ".")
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


def _read_json3(path: Path) -> list[dict[str, Any]]:
    """Read YouTube's JSON3 caption format as timestamped cues."""
    payload = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    cues: list[dict[str, Any]] = []
    for event in payload.get("events", []):
        text = "".join(str(part.get("utf8", "")) for part in event.get("segs", [])).strip()
        if not text:
            continue
        start_ms = int(event.get("tStartMs", 0))
        duration_ms = int(event.get("dDurationMs", 0))
        cues.append({"start": start_ms / 1000, "end": (start_ms + duration_ms) / 1000, "text": text})
    return cues


def _read_xml_captions(path: Path) -> list[dict[str, Any]]:
    """Read yt-dlp's srv3/TTML XML subtitle fallbacks."""
    root = ET.fromstring(path.read_text(encoding="utf-8", errors="replace"))
    cues: list[dict[str, Any]] = []
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1] not in {"text", "p"}:
            continue
        raw_text = "".join(node.itertext()).strip()
        text = html.unescape(_TAG.sub(" ", raw_text)).strip()
        if not text:
            continue
        start_value = node.get("start") or node.get("begin")
        end_value = node.get("end")
        duration_value = node.get("dur")
        if not start_value:
            continue
        try:
            start = _parse_time(start_value) if ":" in start_value else float(start_value)
            if end_value:
                end = _parse_time(end_value) if ":" in end_value else float(end_value)
            else:
                duration = _parse_time(duration_value) if duration_value and ":" in duration_value else float(duration_value or 0)
                end = start + duration
        except ValueError:
            continue
        cues.append({"start": start, "end": end, "text": text})
    return cues


def _read_caption_file(path: Path) -> list[dict[str, Any]]:
    """Read common subtitle formats returned by yt-dlp."""
    if path.suffix.lower() == ".vtt":
        return _read_vtt(path)
    if path.suffix.lower() == ".json3":
        return _read_json3(path)
    if path.suffix.lower() in {".srv3", ".ttml", ".xml"}:
        return _read_xml_captions(path)
    if path.suffix.lower() == ".srt":
        return _read_vtt(path)
    return []


def _javascript_runtime_options() -> dict[str, Any]:
    """Select a supported local runtime for YouTube's JS challenge solver."""
    for runtime, minimum, pattern in (
        ("deno", (2, 3), re.compile(r"deno\s+(\d+)\.(\d+)", re.IGNORECASE)),
        ("node", (22, 0), re.compile(r"v?(\d+)\.(\d+)", re.IGNORECASE)),
    ):
        executable = shutil.which(runtime)
        if not executable:
            continue
        try:
            result = subprocess.run([executable, "--version"], capture_output=True, text=True, timeout=4, check=False)
            match = pattern.search(result.stdout or result.stderr)
            if result.returncode == 0 and match and tuple(map(int, match.groups())) >= minimum:
                return {"js_runtimes": {runtime: {"path": executable}}}
        except (OSError, subprocess.SubprocessError):
            continue
    raise RuntimeError(
        "YouTube caption downloads require Deno 2.3+ or Node.js 22+. Install or update one, then restart Lumen."
    )


def _caption_file_priority(path: Path) -> tuple[int, int, str]:
    """Prefer original English captions and reliable text formats."""
    suffix = path.suffix.lower()
    stem_parts = path.stem.lower().split(".")
    language = stem_parts[-1] if len(stem_parts) > 1 else ""
    language_priority = 0 if language == "en-orig" else 1 if language == "en" else 2
    format_priority = {".vtt": 0, ".json3": 1, ".srv3": 2, ".ttml": 3, ".xml": 4, ".srt": 5}.get(suffix, 9)
    return language_priority, format_priority, path.name


def _select_english_track(info: dict[str, Any]) -> tuple[str, str] | None:
    """Select one English track, preferring creator and original captions over translations."""
    manual = info.get("subtitles") or {}
    automatic = info.get("automatic_captions") or {}

    def rank(language: str) -> tuple[int, str]:
        normalized = language.lower()
        if normalized == "en":
            return 0, normalized
        if normalized == "en-orig":
            return 1, normalized
        if normalized.startswith("en-") and normalized.endswith("-orig"):
            return 2, normalized
        if normalized.startswith("en-"):
            return 3, normalized
        return 9, normalized

    manual_languages = sorted(
        (str(language) for language in manual if str(language).lower() == "en" or str(language).lower().startswith("en-")),
        key=rank,
    )
    if manual_languages:
        return manual_languages[0], "manual"

    automatic_languages = sorted(
        (str(language) for language in automatic if str(language).lower() == "en" or str(language).lower().startswith("en-")),
        key=rank,
    )
    if automatic_languages:
        return automatic_languages[0], "automatic"
    return None


class _YtDlpLogger:
    """Forward yt-dlp diagnostics to the application's logger."""
    def debug(self, message: str) -> None:
        logger.debug("yt-dlp: %s", message)

    def warning(self, message: str) -> None:
        logger.warning("yt-dlp: %s", message)

    def error(self, message: str) -> None:
        logger.error("yt-dlp: %s", message)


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
        try:
            from yt_dlp import YoutubeDL
        except ModuleNotFoundError as exc:
            if exc.name == "yt_dlp":
                raise RuntimeError(
                    "yt-dlp is missing from the backend's active Python environment. "
                    "Install backend/requirements.txt in that environment, then restart the backend."
                ) from exc
            raise

        url = _validate_youtube_url(url)
        work_dir = settings.data_dir / "youtube" / job_id
        work_dir.mkdir(parents=True, exist_ok=True)
        options: dict[str, Any] = {
            "skip_download": True,
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": ["en.*", "en"],
            "subtitlesformat": "vtt/best",
            "outtmpl": str(work_dir / "%(id)s.%(ext)s"),
            "quiet": True,
            "logger": _YtDlpLogger(),
            # Python installs include yt-dlp-ejs through the [default] extra;
            # this lets yt-dlp refresh the solver if its bundled copy is absent.
            "remote_components": ["ejs:github"],
            "sleep_interval_requests": 2.0,
            "sleep_interval_subtitles": 2.0,
            "noplaylist": True,
        }
        options.update(_javascript_runtime_options())
        _set_job(job_id, status="processing", progress=8, message="Downloading available captions")
        with YoutubeDL(options) as downloader:
            info = downloader.extract_info(url, download=False)
            if not info:
                raise ValueError("yt-dlp could not read this video.")
            selected_track = _select_english_track(info)
            if not selected_track:
                raise ValueError("No English captions are available for this video.")
            language, track_type = selected_track
            # Request a single exact language. Broad en.* matching can trigger several
            # requests, including translated tracks that YouTube rate-limits more often.
            downloader.params.update({
                "subtitleslangs": [f"^{re.escape(language)}$"],
                "writesubtitles": track_type == "manual",
                "writeautomaticsub": track_type == "automatic",
                "sleep_interval_subtitles": 60.0 if track_type == "automatic" and not language.lower().endswith("-orig") else 2.0,
            })
            if track_type == "automatic" and not language.lower().endswith("-orig"):
                _set_job(job_id, message="Waiting before fetching translated captions to reduce YouTube rate limits")
            downloader.process_ie_result(info, download=True)
            info = downloader.sanitize_info(info)

        supported_extensions = {".vtt", ".json3", ".srv3", ".ttml", ".xml", ".srt"}
        subtitle_files = sorted(
            (path for path in work_dir.iterdir() if path.is_file() and path.suffix.lower() in supported_extensions),
            key=_caption_file_priority,
        )
        if not subtitle_files:
            raise ValueError(
                "yt-dlp could not download English captions. The video may have captions disabled, "
                "be private or age-restricted, or YouTube may be rate-limiting this connection."
            )
        transcript_path = subtitle_files[0]
        cues = _read_caption_file(transcript_path)
        if not cues:
            raise ValueError(
                f"yt-dlp saved captions as {transcript_path.suffix}, but Lumen could not parse that caption file."
            )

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
        message = str(exc)
        if "HTTP Error 429" in message or "Too Many Requests" in message:
            message = (
                "YouTube rate-limited the caption request (HTTP 429). Wait a few minutes and retry. "
                "Creator captions or original-language captions are less likely to be rate-limited."
            )
        _set_job(job_id, status="failed", progress=0, message=message)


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
