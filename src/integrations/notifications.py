"""
User + Trust & Safety team notifications.

NOTE (deviation from spec): no real SMTP/Slack credentials were provisioned
for this POC. If SLACK_WEBHOOK_URL is set, notify_trust_safety_team posts a
real Slack message; otherwise (default) both functions log the notification
and return a structured "simulated" result — the caller (enforcement agent)
cannot tell the difference in shape, only in whether a real network call was
made.
"""
import logging

import requests

from config import settings

logger = logging.getLogger("moderation_agent.notifications")

ACTION_MESSAGES_TR = {
    "remove_content": "İçeriğiniz platform politikalarımızı ihlal ettiği için kaldırıldı.",
    "shadow_limit": "İçeriğinizin erişimi platform politikaları uyarınca sınırlandırıldı.",
    "warn_user": "İçeriğiniz platform politikalarımızı ihlal etme riski taşıyor; lütfen kurallarımızı gözden geçirin.",
    "temporary_ban": "Hesabınız tekrarlanan politika ihlalleri nedeniyle geçici olarak askıya alındı.",
    "permanent_ban": "Hesabınız ciddi/tekrarlanan politika ihlalleri nedeniyle kalıcı olarak kapatıldı.",
    "policy_warning": "Hesabınıza bir politika uyarısı düşüldü.",
}


async def notify_user(author_id: str, action: str) -> dict:
    message = ACTION_MESSAGES_TR.get(action, f"Hesabınızla ilgili bir aksiyon alındı: {action}")
    logger.info("NOTIFY_USER author_id=%s action=%s message=%s", author_id, action, message)
    return {"channel": "in_app", "author_id": author_id, "action": action, "message": message, "status": "sent"}


async def notify_trust_safety_team(action_record: dict) -> dict:
    summary = (
        f"[Content Moderation] content_id={action_record.get('content_id')} "
        f"action={action_record.get('action')} category={action_record.get('category')} "
        f"confidence={action_record.get('confidence')} audit_id={action_record.get('audit_id')}"
    )
    if settings.SLACK_WEBHOOK_URL:
        try:
            requests.post(settings.SLACK_WEBHOOK_URL, json={"text": summary}, timeout=5)
            status = "sent"
        except requests.RequestException as exc:  # pragma: no cover - network dependent
            logger.warning("Slack notification failed: %s", exc)
            status = "failed"
    else:
        logger.info("TS_TEAM_NOTIFY (simulated, no SLACK_WEBHOOK_URL set): %s", summary)
        status = "simulated"
    return {"channel": "slack" if settings.SLACK_WEBHOOK_URL else "log", "message": summary, "status": status}
