"""
Enforcement & Notification Agent.

Görevi: Aksiyonu uygular (kaldır/uyar/sınırla/yasakla), kullanıcıya ve Trust
& Safety ekibine bildirim gönderir.
"""
from db.connection import save_audit_log
from integrations import platform_api
from integrations.notifications import notify_trust_safety_team, notify_user

ACTION_HANDLERS = {
    "remove_content": lambda c: platform_api.remove(c["content_id"]),
    "shadow_limit": lambda c: platform_api.limit_reach(c["content_id"]),
    "warn_user": lambda c: notify_user(c["author_id"], "policy_warning"),
    "temporary_ban": lambda c: platform_api.suspend_user(c["author_id"], days=7),
    "permanent_ban": lambda c: platform_api.ban_user(c["author_id"]),
}


async def enforce(action_record: dict) -> dict:
    handler = ACTION_HANDLERS.get(action_record["action"])
    if handler:
        await handler(action_record)

    if action_record["action"] != "no_action":
        await notify_user(action_record["author_id"], action_record["action"])

    await notify_trust_safety_team(action_record)
    save_audit_log(action_record)
    return {"status": "enforced", "audit_id": action_record["audit_id"]}
