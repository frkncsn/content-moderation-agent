import pytest

from agents.enforcement_notification_agent import enforce
from tests.conftest import SAMPLE_REMOVE_ACTION


@pytest.mark.asyncio
async def test_en_001_remove_content_action(mock_platform_api):
    """EN-001: Icerik Kaldirma Aksiyonu."""
    result = await enforce(SAMPLE_REMOVE_ACTION)
    assert SAMPLE_REMOVE_ACTION["content_id"] in mock_platform_api["remove"]
    assert result["status"] == "enforced"
    assert result["audit_id"] == SAMPLE_REMOVE_ACTION["audit_id"]


@pytest.mark.asyncio
async def test_en_002_user_notification_sent(mock_platform_api):
    """EN-002: Kullanici Bildirimi Gonderimi (action != no_action)."""
    warn_action = {**SAMPLE_REMOVE_ACTION, "action": "warn_user", "audit_id": "test-audit-2"}
    await enforce(warn_action)
    author_ids_notified = [author_id for author_id, _action in mock_platform_api["notify_user"]]
    assert warn_action["author_id"] in author_ids_notified


@pytest.mark.asyncio
async def test_no_action_does_not_notify_user(mock_platform_api):
    no_action_record = {**SAMPLE_REMOVE_ACTION, "action": "no_action", "audit_id": "test-audit-3"}
    await enforce(no_action_record)
    assert mock_platform_api["notify_user"] == []
