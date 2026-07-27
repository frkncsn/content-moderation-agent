import time

import pytest

from agents.orchestrator import ContentQueue, calculate_priority, orchestrate_content_review
from db.connection import get_review_item, list_review_queue, save_feedback
from tests.conftest import (
    CLEAN_CONTENT_RESPONSE,
    SAMPLE_CONTENT_EVENT,
    mock_claude_response,
)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_it_001_full_pipeline(monkeypatch, mock_platform_api):
    """IT-001: End-to-End Icerik Inceleme Pipeline (Orchestrator -> ...
    -> Enforcement), mocked Claude API + mocked platform API."""
    medium_risk_response = {
        "scores": {
            "nefret_soylemi": 22,
            "siddet": 5,
            "cinsel_icerik": 0,
            "spam": 5,
            "yanlis_bilgi": 0,
            "taciz": 92,
            "zararli_faaliyetler": 0,
        },
        "context_flags": [],
        "overall_risk": "high",
    }
    with mock_claude_response(monkeypatch, medium_risk_response):
        start = time.time()
        result = await orchestrate_content_review(SAMPLE_CONTENT_EVENT)
        elapsed = time.time() - start

    assert result["status"] in ["enforced", "pending_human_review"]
    assert elapsed < 5


@pytest.mark.integration
@pytest.mark.asyncio
async def test_it_002_human_review_feedback_loop(monkeypatch, mock_platform_api):
    """IT-002: Insan Review Kararinin Geri Beslenmesi."""
    gray_zone_response = {
        "scores": {
            "nefret_soylemi": 5,
            "siddet": 2,
            "cinsel_icerik": 0,
            "spam": 3,
            "yanlis_bilgi": 0,
            "taciz": 65,  # human_review_threshold=50, auto_action_threshold=85 -> gray zone
            "zararli_faaliyetler": 0,
        },
        "context_flags": [],
        "overall_risk": "medium",
    }
    with mock_claude_response(monkeypatch, gray_zone_response):
        result = await orchestrate_content_review(
            {**SAMPLE_CONTENT_EVENT, "id": "post_gray_zone"}
        )

    assert result["status"] == "pending_human_review"

    pending_items = list_review_queue(status="pending")
    matching = [item for item in pending_items if item["content_id"] == "post_gray_zone"]
    assert len(matching) == 1
    review_item = matching[0]

    feedback_id = save_feedback(
        content_id=review_item["content_id"],
        review_queue_id=review_item["id"],
        ai_scores=gray_zone_response["scores"],
        ai_category=review_item["category"],
        ai_confidence=review_item["confidence"],
        human_decision="remove",
        human_notes="Confirmed harassment on manual review.",
    )
    assert feedback_id is not None
    assert get_review_item(review_item["id"]) is not None


@pytest.mark.integration
def test_it_003_priority_queue_ordering(fake_redis):
    """IT-003: Yuksek Hacimli Kuyruk Onceliklendirmesi — viral content should
    be dequeued within the first 5 items even amongst 99 non-viral ones."""
    queue = ContentQueue()

    viral_event = {"report_count": 1, "velocity": "viral"}
    viral_priority = calculate_priority(viral_event)
    queue.enqueue("viral_post", viral_priority)

    for i in range(99):
        normal_event = {"report_count": i % 3}
        queue.enqueue(f"post_{i}", calculate_priority(normal_event))

    assert queue.size() == 100

    dequeue_order = []
    for _ in range(5):
        dequeue_order.append(queue.dequeue_next())

    assert "viral_post" in dequeue_order
