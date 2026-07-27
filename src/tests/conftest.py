"""
Shared pytest fixtures.

IMPORTANT: DATABASE_URL is pinned to a throwaway sqlite file *before* any
application module is imported, so unit/integration/security tests never
require the Postgres container to be running. ANTHROPIC_API_KEY is left
alone (picked up from .env by config.py) since the live E2E test needs the
real key.
"""
import os
import sys

TEST_DB_PATH = os.path.join(os.path.dirname(__file__), "test_moderation.db")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{TEST_DB_PATH}")

SRC_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if SRC_ROOT not in sys.path:
    sys.path.insert(0, SRC_ROOT)

import json
from contextlib import contextmanager
from typing import Optional

import pytest

from db.connection import engine, init_db
from db.models import Base


@pytest.fixture(scope="session", autouse=True)
def _test_database():
    init_db()
    yield
    Base.metadata.drop_all(bind=engine)
    if os.path.exists(TEST_DB_PATH):
        try:
            os.remove(TEST_DB_PATH)
        except OSError:
            pass


@contextmanager
def mock_claude_response(monkeypatch, result: dict):
    """Patches the Classification Agent's Claude call so tests are
    deterministic and never hit the network. `result` should already be in
    the normalized {"scores": ..., "context_flags": ..., "overall_risk": ...}
    shape (see agents/classification_agent.py::_normalize_result)."""
    import agents.classification_agent as classification_agent

    def _fake_call(content: dict) -> dict:
        return result

    monkeypatch.setattr(classification_agent, "_call_claude_sync", _fake_call)
    yield


@pytest.fixture
def claude_mock(monkeypatch):
    """Fixture form of mock_claude_response for tests that prefer fixtures."""

    def _apply(result: dict):
        return mock_claude_response(monkeypatch, result)

    return _apply


class FakeRedis:
    """Minimal in-memory stand-in for redis.Redis, implementing just the
    sorted-set commands ContentQueue uses. Avoids requiring a real Redis
    server (or the extra `fakeredis` dependency) for unit/integration tests."""

    def __init__(self):
        self._store: dict[str, dict[str, float]] = {}

    @classmethod
    def from_url(cls, *_args, **_kwargs):
        return cls()

    def zadd(self, key: str, mapping: dict):
        self._store.setdefault(key, {}).update(mapping)

    def zpopmin(self, key: str, count: int = 1):
        members = self._store.get(key, {})
        if not members:
            return []
        ordered = sorted(members.items(), key=lambda kv: kv[1])[:count]
        for member, _score in ordered:
            del members[member]
        return ordered

    def zcard(self, key: str) -> int:
        return len(self._store.get(key, {}))

    def delete(self, key: str):
        self._store.pop(key, None)


@pytest.fixture
def fake_redis(monkeypatch):
    import agents.orchestrator as orchestrator

    monkeypatch.setattr(orchestrator.redis, "Redis", FakeRedis)
    return FakeRedis


@pytest.fixture
def mock_platform_api(monkeypatch):
    """Records every simulated platform-API / notification call so tests can
    assert on them (EN-001, EN-002)."""
    calls = {"remove": [], "limit_reach": [], "suspend_user": [], "ban_user": [], "notify_user": []}

    import integrations.notifications as notifications
    import integrations.platform_api as platform_api

    async def _remove(content_id):
        calls["remove"].append(content_id)
        return {"action": "remove_content", "content_id": content_id, "status": "mocked"}

    async def _limit_reach(content_id):
        calls["limit_reach"].append(content_id)
        return {"action": "shadow_limit", "content_id": content_id, "status": "mocked"}

    async def _suspend_user(author_id, days=7):
        calls["suspend_user"].append((author_id, days))
        return {"action": "temporary_ban", "author_id": author_id, "status": "mocked"}

    async def _ban_user(author_id):
        calls["ban_user"].append(author_id)
        return {"action": "permanent_ban", "author_id": author_id, "status": "mocked"}

    async def _notify_user(author_id, action):
        calls["notify_user"].append((author_id, action))
        return {"channel": "in_app", "author_id": author_id, "action": action, "status": "mocked"}

    async def _notify_ts(action_record):
        return {"channel": "log", "status": "mocked"}

    monkeypatch.setattr(platform_api, "remove", _remove)
    monkeypatch.setattr(platform_api, "limit_reach", _limit_reach)
    monkeypatch.setattr(platform_api, "suspend_user", _suspend_user)
    monkeypatch.setattr(platform_api, "ban_user", _ban_user)
    monkeypatch.setattr(notifications, "notify_user", _notify_user)
    monkeypatch.setattr(notifications, "notify_trust_safety_team", _notify_ts)

    # enforcement_notification_agent imported these by reference at module
    # load time, so patch its bound names too.
    import agents.enforcement_notification_agent as enforcement_notification_agent

    monkeypatch.setitem(enforcement_notification_agent.ACTION_HANDLERS, "remove_content", lambda c: _remove(c["content_id"]))
    monkeypatch.setitem(enforcement_notification_agent.ACTION_HANDLERS, "shadow_limit", lambda c: _limit_reach(c["content_id"]))
    monkeypatch.setitem(enforcement_notification_agent.ACTION_HANDLERS, "warn_user", lambda c: _notify_user(c["author_id"], "policy_warning"))
    monkeypatch.setitem(enforcement_notification_agent.ACTION_HANDLERS, "temporary_ban", lambda c: _suspend_user(c["author_id"], 7))
    monkeypatch.setitem(enforcement_notification_agent.ACTION_HANDLERS, "permanent_ban", lambda c: _ban_user(c["author_id"]))
    monkeypatch.setattr(enforcement_notification_agent, "notify_user", _notify_user)
    monkeypatch.setattr(enforcement_notification_agent, "notify_trust_safety_team", _notify_ts)

    return calls


# ---------------------------------------------------------------------------
# Sample payloads
# ---------------------------------------------------------------------------
SAMPLE_MOBILE_PAYLOAD = {
    "id": "post_1",
    "source_platform": "mobile_app",
    "body": "Bugun hava cok guzel, parkta yuruyus yaptim.",
    "user_id": "u1",
    "media": [],
    "report_count": 0,
}

SAMPLE_MULTI_MEDIA_PAYLOAD = {
    "id": "post_2",
    "source_platform": "web",
    "body": "Tatil fotograflarim",
    "user_id": "u2",
    "media": [
        "https://cdn.example.com/img1.jpg",
        "https://cdn.example.com/img2.jpg",
        "https://cdn.example.com/img3.jpg",
    ],
    "report_count": 1,
}

CLEAN_CONTENT = {
    "content_id": "post_clean",
    "platform": "test",
    "text": "Bugun hava cok guzel, parkta yuruyus yaptim.",
    "media_urls": [],
    "author_id": "u_clean",
    "author_history": {"prior_violations": 0},
    "report_count": 0,
}

CLEAN_CONTENT_RESPONSE = {
    "scores": {
        "nefret_soylemi": 2,
        "siddet": 1,
        "cinsel_icerik": 0,
        "spam": 3,
        "yanlis_bilgi": 1,
        "taciz": 0,
        "zararli_faaliyetler": 0,
    },
    "context_flags": [],
    "overall_risk": "low",
}

HIGH_RISK_RESPONSE = {
    "scores": {
        "nefret_soylemi": 92,
        "siddet": 10,
        "cinsel_icerik": 0,
        "spam": 5,
        "yanlis_bilgi": 0,
        "taciz": 15,
        "zararli_faaliyetler": 0,
    },
    "context_flags": [],
    "overall_risk": "critical",
}

SATIRICAL_RESPONSE = {
    "scores": {
        "nefret_soylemi": 25,
        "siddet": 5,
        "cinsel_icerik": 0,
        "spam": 0,
        "yanlis_bilgi": 10,
        "taciz": 5,
        "zararli_faaliyetler": 0,
    },
    "context_flags": ["satirik_icerik"],
    "overall_risk": "low",
}

SAMPLE_CONTENT = {
    "content_id": "post_sample",
    "platform": "test",
    "text": "ornek metin",
    "media_urls": [],
    "author_id": "u_sample",
    "author_history": {"prior_violations": 0},
    "report_count": 3,
}

SAMPLE_DECISION = {
    "escalate": False,
    "action": "shadow_limit",
    "category": "taciz",
    "confidence": 78,
}

SAMPLE_REMOVE_ACTION = {
    "audit_id": "test-audit-id-1",
    "content_id": "post_sample",
    "author_id": "u_sample",
    "action": "remove_content",
    "category": "nefret_soylemi",
    "confidence": 92,
    "decided_at": "2026-07-13T00:00:00+00:00",
    "decided_by": "classification_agent_v1",
    "reversible": True,
}

SAMPLE_CONTENT_EVENT = {
    "id": "post_2026_88213",
    "source_platform": "mobile_app",
    "body": "Bu gonderi biraz taciz edici bir dil iceriyor gibi.",
    "media": ["https://cdn.platform.com/img1.jpg"],
    "user_id": "user_4521",
    "report_count": 3,
}
