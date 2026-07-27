import time
import uuid

import pytest
from fastapi.testclient import TestClient

from main import app
from tests.conftest import mock_claude_response

client = TestClient(app)


@pytest.mark.e2e
def test_e2e_001_reported_content_review_and_action(monkeypatch):
    """E2E-001: "Kullanici sikayeti gelen icerigi incele ve aksiyon al"

    Full HTTP flow: submit -> normalize -> classify -> policy decide ->
    audit format -> enforce -> notify -> fetch decision.
    """
    harassment_response = {
        "scores": {
            "nefret_soylemi": 22,
            "siddet": 5,
            "cinsel_icerik": 0,
            "spam": 5,
            "yanlis_bilgi": 0,
            "taciz": 78,
            "zararli_faaliyetler": 0,
        },
        "context_flags": [],
        "overall_risk": "medium",
    }
    content_id = f"post_e2e_{uuid.uuid4().hex[:8]}"
    payload = {
        "id": content_id,
        "source_platform": "mobile_app",
        "body": "Bu gonderi bir kullaniciyi hedef alan asagilayici ifadeler iceriyor.",
        "media": ["https://cdn.platform.com/img1.jpg"],
        "user_id": "user_4521",
        "report_count": 3,
    }

    start = time.time()
    with mock_claude_response(monkeypatch, harassment_response):
        submit_response = client.post("/content/submit", json=payload)
    elapsed = time.time() - start

    # Step 1: HTTP 202
    assert submit_response.status_code == 202
    body = submit_response.json()
    assert body["content_id"] == content_id

    # Steps 2-6: pipeline ran end to end
    result = body["result"]
    assert result["status"] == "enforced"
    assert result["decision"]["category"] == "taciz"
    assert result["decision"]["action"] is not None
    assert result["audit_record"]["audit_id"]

    # Step 8: GET /content/{id}/decision
    decision_response = client.get(f"/content/{content_id}/decision")
    assert decision_response.status_code == 200
    assert decision_response.json()["decision"]["content_id"] == content_id

    assert elapsed < 5


@pytest.mark.e2e
def test_e2e_002_gray_zone_routes_to_human_review(monkeypatch):
    """E2E-002: Belirsiz Vakanin Insan Moderatore Yonlendirilmesi."""
    gray_zone_response = {
        "scores": {
            "nefret_soylemi": 60,
            "siddet": 5,
            "cinsel_icerik": 0,
            "spam": 5,
            "yanlis_bilgi": 0,
            "taciz": 10,
            "zararli_faaliyetler": 0,
        },
        "context_flags": [],
        "overall_risk": "medium",
    }
    content_id = f"post_gray_{uuid.uuid4().hex[:8]}"
    payload = {
        "id": content_id,
        "source_platform": "web",
        "body": "belirsiz icerik ornegi",
        "user_id": "user_9999",
        "report_count": 1,
    }

    with mock_claude_response(monkeypatch, gray_zone_response):
        submit_response = client.post("/content/submit", json=payload)

    assert submit_response.status_code == 202
    result = submit_response.json()["result"]
    assert result["status"] == "pending_human_review"

    queue_response = client.get("/review-queue")
    assert queue_response.status_code == 200
    queue_items = queue_response.json()["items"]
    matching = [item for item in queue_items if item["content_id"] == content_id]
    assert len(matching) == 1
    review_id = matching[0]["id"]

    resolve_response = client.post(
        f"/review-queue/{review_id}/resolve",
        json={"decision": "shadow_limit", "notes": "Human moderator confirmed borderline case."},
    )
    assert resolve_response.status_code == 200
    assert resolve_response.json()["status"] == "resolved"
    assert resolve_response.json()["feedback_id"] is not None
