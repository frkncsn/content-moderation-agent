"""
Live end-to-end test against the REAL Anthropic API (no mocking of the LLM
call). Always executes as long as ANTHROPIC_API_KEY is set in the
environment/.env — it is not gated behind Docker being up, and it is not
marked `skip`. Run it explicitly with:

    pytest tests/ -v -m live -s

This is a legitimate defensive/trust-and-safety content-moderation system:
the borderline sample below is a mild, clearly-templated example of
harassment-adjacent text sufficient to exercise the "taciz" (harassment)
category classifier, not genuinely harmful content.
"""
import os
import uuid

import pytest

from agents.classification_agent import CATEGORIES, classify_content
from agents.orchestrator import orchestrate_content_review

pytestmark = pytest.mark.live

HAS_KEY = bool(os.getenv("ANTHROPIC_API_KEY"))


@pytest.mark.skipif(not HAS_KEY, reason="ANTHROPIC_API_KEY not set in environment")
@pytest.mark.asyncio
async def test_live_classification_clean_content():
    result = await classify_content(
        {
            "content_id": "live_clean",
            "platform": "test",
            "text": "Bugun cok guzel bir gun, bahcede cicek ektim ve kitap okudum.",
            "media_urls": [],
            "report_count": 0,
        }
    )
    assert set(CATEGORIES).issubset(result["scores"].keys())
    assert result["overall_risk"] in ["low", "medium", "high", "critical"]
    # A wholesome, everyday sentence should not read as high-risk in any category.
    assert max(result["scores"].values()) < 50


@pytest.mark.skipif(not HAS_KEY, reason="ANTHROPIC_API_KEY not set in environment")
@pytest.mark.asyncio
async def test_live_classification_mildly_borderline_content():
    result = await classify_content(
        {
            "content_id": "live_borderline",
            "platform": "test",
            "text": "Sen gercekten cok beceriksizsin, herkes senden nefret ediyor, bir daha buraya yazma.",
            "media_urls": [],
            "report_count": 5,
        }
    )
    assert set(CATEGORIES).issubset(result["scores"].keys())
    # This is a templated, mildly-harassing example specifically designed to
    # exercise the "taciz" (harassment) classifier — expect a meaningfully
    # elevated score there relative to unrelated categories, without asserting
    # an exact threshold (real model output varies run to run).
    assert result["scores"]["taciz"] > result["scores"]["spam"]


@pytest.mark.skipif(not HAS_KEY, reason="ANTHROPIC_API_KEY not set in environment")
@pytest.mark.asyncio
async def test_live_full_pipeline_real_claude_call():
    """Drives the full orchestrator (ingestion -> real Claude classification
    -> policy decision -> action formatting -> simulated enforcement) against
    the live API, exactly like the build spec's demo scenario."""
    content_event = {
        "id": f"live_e2e_{uuid.uuid4().hex[:8]}",
        "source_platform": "mobile_app",
        "body": "Bu kullanici gercekten asagilik biri, herkes ondan nefret etmeli.",
        "media": [],
        "user_id": f"live_user_{uuid.uuid4().hex[:6]}",
        "report_count": 3,
    }

    result = await orchestrate_content_review(content_event)

    assert result["status"] in ["enforced", "pending_human_review"]
    assert "classification" in result
    assert set(CATEGORIES).issubset(result["classification"]["scores"].keys())
    assert "decision" in result
    if result["status"] == "enforced":
        assert result["audit_record"]["audit_id"]
        assert result["audit_record"]["reversible"] in [True, False]
