"""
Client for the host platform's moderation-enforcement API.

NOTE (deviation from spec): the spec's `platform_api.remove(...)` /
`.limit_reach(...)` / `.suspend_user(...)` / `.ban_user(...)` assume a real
upstream social-media platform API. No such platform/credentials were
provisioned for this POC, so this module runs in "simulated" mode: every call
is logged and returned as a structured dict describing the action that
*would* have been sent to the platform. This mirrors how project 05's
integrations/github_client.py handles a similarly unprovisioned dependency.

If a real endpoint is ever wired up, set PLATFORM_API_BASE_URL (not currently
read) and swap the bodies below for real `requests` calls — the function
signatures are already what enforcement_notification_agent.py expects.
"""
import logging
from datetime import datetime, timezone

logger = logging.getLogger("moderation_agent.platform_api")


async def remove(content_id: str) -> dict:
    logger.info("PLATFORM_API remove_content content_id=%s", content_id)
    return {
        "action": "remove_content",
        "content_id": content_id,
        "status": "simulated_ok",
        "at": datetime.now(timezone.utc).isoformat(),
    }


async def limit_reach(content_id: str) -> dict:
    logger.info("PLATFORM_API shadow_limit content_id=%s", content_id)
    return {
        "action": "shadow_limit",
        "content_id": content_id,
        "status": "simulated_ok",
        "at": datetime.now(timezone.utc).isoformat(),
    }


async def suspend_user(author_id: str, days: int = 7) -> dict:
    logger.info("PLATFORM_API suspend_user author_id=%s days=%s", author_id, days)
    return {
        "action": "temporary_ban",
        "author_id": author_id,
        "days": days,
        "status": "simulated_ok",
        "at": datetime.now(timezone.utc).isoformat(),
    }


async def ban_user(author_id: str) -> dict:
    logger.info("PLATFORM_API ban_user author_id=%s", author_id)
    return {
        "action": "permanent_ban",
        "author_id": author_id,
        "status": "simulated_ok",
        "at": datetime.now(timezone.utc).isoformat(),
    }
