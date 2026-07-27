from agents.content_ingestion_agent import normalize_content
from tests.conftest import SAMPLE_MOBILE_PAYLOAD, SAMPLE_MULTI_MEDIA_PAYLOAD


def test_ci_001_normalize_text_content():
    """CI-001: Standart Metin Icerigi Normalize Etme."""
    result = normalize_content(SAMPLE_MOBILE_PAYLOAD)
    assert result["content_id"] == "post_1"
    assert result["author_id"] == "u1"
    assert result["content_type"] in ["text", "image", "video", "mixed"]
    assert result["text"]


def test_ci_002_normalize_multi_media_content():
    """CI-002: Cok Medyali Icerik Normalize Etme."""
    result = normalize_content(SAMPLE_MULTI_MEDIA_PAYLOAD)
    assert len(result["media_urls"]) == 3
    assert result["content_type"] in ["image", "mixed"]


def test_normalize_content_falls_back_to_body_when_no_caption():
    payload = {**SAMPLE_MOBILE_PAYLOAD, "id": "post_3"}
    result = normalize_content(payload)
    assert result["text"] == payload["body"]


def test_normalize_content_includes_author_history():
    result = normalize_content(SAMPLE_MOBILE_PAYLOAD)
    assert "author_history" in result
    assert "prior_violations" in result["author_history"]
