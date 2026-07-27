"""
Content Ingestion Agent.

Görevi: Farklı platformlardan (web, mobil, API) gelen metin/görsel/video meta
verisini standart formata normalize eder.
"""
from datetime import datetime, timezone

from db.connection import get_author_moderation_history

VIDEO_EXTENSIONS = (".mp4", ".mov", ".avi", ".webm", ".mkv")
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".webp")


def detect_content_type(raw_event: dict) -> str:
    media = raw_event.get("media", []) or []
    has_media = bool(media)
    has_video = any(str(m).lower().endswith(VIDEO_EXTENSIONS) for m in media)
    has_text = bool((raw_event.get("caption") or raw_event.get("body") or "").strip())

    if has_video and has_text:
        return "mixed"
    if has_video:
        return "video"
    if has_media and has_text:
        return "mixed"
    if has_media:
        # Covers recognized image extensions and unrecognized-but-present
        # media (e.g. a bare CDN URL with no file extension) alike.
        return "image"
    return "text"


def normalize_content(raw_event: dict) -> dict:
    """CI-001 / CI-002: normalizes a raw platform payload into the standard
    content object used by every downstream agent."""
    author_id = raw_event.get("user_id") or raw_event.get("author_id")
    normalized = {
        "content_id": raw_event["id"],
        "platform": raw_event.get("source_platform", "unknown"),
        "content_type": detect_content_type(raw_event),
        "text": raw_event.get("caption") or raw_event.get("body") or "",
        "media_urls": list(raw_event.get("media", []) or []),
        "author_id": author_id,
        "author_history": get_author_moderation_history(author_id) if author_id else {
            "prior_violations": 0,
            "last_action": None,
        },
        "report_count": raw_event.get("report_count", 0),
        "created_at": raw_event.get("timestamp") or datetime.now(timezone.utc).isoformat(),
    }
    return normalized
