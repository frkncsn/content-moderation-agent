import logging

from fastapi import APIRouter, HTTPException, status

from agents.orchestrator import orchestrate_content_review
from api.schemas import AppealRequest, ContentSubmitRequest, ResolveReviewRequest
from db.connection import (
    get_audit_log_for_content,
    get_latest_decision,
    get_review_item,
    list_review_queue,
    resolve_review_item,
    save_appeal,
    save_feedback,
)

logger = logging.getLogger("moderation_agent.api")

router = APIRouter()

CATEGORY_LABELS_TR = {
    "nefret_soylemi": "nefret söylemi",
    "siddet": "şiddet",
    "cinsel_icerik": "cinsel içerik",
    "spam": "spam",
    "yanlis_bilgi": "yanlış bilgi",
    "taciz": "taciz",
    "zararli_faaliyetler": "zararlı faaliyetler",
}

ACTION_LABELS_TR = {
    "remove_content": "içerik kaldırıldı",
    "shadow_limit": "içerik erişimi sınırlandırıldı",
    "warn_user": "kullanıcı uyarıldı",
    "temporary_ban": "hesap geçici olarak askıya alındı",
    "permanent_ban": "hesap kalıcı olarak kapatıldı",
    "no_action": "aksiyon alınmadı",
}


@router.post("/content/submit", status_code=status.HTTP_202_ACCEPTED)
async def submit_content(payload: ContentSubmitRequest):
    """POST /content/submit — E2E-001 step 1 expects HTTP 202 ("queued").

    Deviation note: the pipeline here actually completes synchronously
    within the same request (it's fast enough to meet the < 5s target in
    IT-001), so the 202 response body already contains the final result
    rather than requiring a follow-up poll. This keeps the endpoint's
    contract (202 = accepted for processing) while avoiding the complexity
    of a separate async worker for a POC of this scope.
    """
    raw_event = payload.model_dump(exclude_none=False)
    try:
        result = await orchestrate_content_review(raw_event)
    except Exception:
        logger.exception("Pipeline failed for content_id=%s", payload.id)
        raise HTTPException(status_code=502, detail="content moderation pipeline failed")

    return {
        "status": result.get("status", "enforced"),
        "content_id": result.get("content_id", payload.id),
        "priority": result.get("priority"),
        "result": result,
    }


@router.get("/content/{content_id}/decision")
async def get_decision(content_id: str):
    """GET /content/{id}/decision — returns the decision + a plain-language
    justification and appeal instructions (SEC-003: transparency / right to
    appeal)."""
    decision = get_latest_decision(content_id)
    if not decision:
        raise HTTPException(status_code=404, detail="no decision found for this content_id")

    audit_entries = get_audit_log_for_content(content_id)

    category_label = CATEGORY_LABELS_TR.get(decision.get("category"), decision.get("category"))
    action_label = ACTION_LABELS_TR.get(decision.get("action"), decision.get("action"))

    if decision.get("escalate"):
        explanation = (
            f"Bu içerik '{category_label}' kategorisinde belirsiz bir güven "
            f"skoruyla (%{decision.get('confidence')}) işaretlendi ve insan "
            "moderatöre yönlendirildi; henüz otomatik bir aksiyon alınmadı."
        )
    elif decision.get("action") and decision.get("action") != "no_action":
        explanation = (
            f"Bu içerik '{category_label}' kategorisinde %{decision.get('confidence')} "
            f"güven skoruyla değerlendirildi ve şu aksiyon uygulandı: {action_label}."
        )
    else:
        explanation = "Bu içerik incelendi ve herhangi bir politika ihlali tespit edilmedi."

    return {
        "content_id": content_id,
        "decision": decision,
        "audit_trail": audit_entries,
        "explanation": explanation,
        "appeal": {
            "available": True,
            "how_to_appeal": f"POST /content/{content_id}/appeal ile itiraz gönderebilirsiniz.",
        },
    }


@router.post("/content/{content_id}/appeal", status_code=status.HTTP_202_ACCEPTED)
async def appeal_content_decision(content_id: str, payload: AppealRequest):
    """Addition beyond the spec's literal endpoint list, required to satisfy
    SEC-003 ("itiraz mekanizması API'de mevcuttur"). Reuses the human review
    queue so an appeal is triaged the same way a gray-zone escalation is."""
    decision = get_latest_decision(content_id)
    if not decision:
        raise HTTPException(status_code=404, detail="no decision found for this content_id")

    from db.connection import add_to_review_queue

    review_id = add_to_review_queue(
        content_id=content_id,
        author_id=payload.author_id,
        category=decision.get("category"),
        confidence=decision.get("confidence", 0),
        reason=f"user_appeal: {payload.message or '(no message)'}",
        source="user_appeal",
    )
    appeal_id = save_appeal(content_id, payload.author_id, payload.message)
    return {"status": "appeal_submitted", "appeal_id": appeal_id, "review_queue_id": review_id}


@router.get("/review-queue")
async def get_review_queue(status_filter: str = "pending"):
    """GET /review-queue — İnsan review'a yönlendirilmiş bekleyen içerikleri
    listeler."""
    return {"items": list_review_queue(status=status_filter)}


@router.post("/review-queue/{review_id}/resolve")
async def resolve_review_queue_item(review_id: str, payload: ResolveReviewRequest):
    """POST /review-queue/{id}/resolve — İnsan moderatörün nihai kararını
    kaydeder (model geri bildirim döngüsü için kullanılır, IT-002)."""
    item = get_review_item(review_id)
    if not item:
        raise HTTPException(status_code=404, detail="review queue item not found")

    ai_decision = get_latest_decision(item["content_id"]) or {}
    ok = resolve_review_item(review_id, payload.decision, payload.notes)
    if not ok:
        raise HTTPException(status_code=404, detail="review queue item not found")

    feedback_id = save_feedback(
        content_id=item["content_id"],
        review_queue_id=review_id,
        ai_scores=ai_decision.get("scores", {}),
        ai_category=ai_decision.get("category"),
        ai_confidence=ai_decision.get("confidence", 0),
        human_decision=payload.decision,
        human_notes=payload.notes,
    )

    enforcement_result = None
    if payload.enforce and payload.decision != "no_action":
        from agents.action_formatter_agent import format_action
        from agents.enforcement_notification_agent import enforce
        from db.connection import get_content_item

        content = get_content_item(item["content_id"]) or {"content_id": item["content_id"]}
        content["author_id"] = item.get("author_id") or content.get("author_id")
        content["author_history"] = {"prior_violations": 0}
        human_decision_record = {
            "action": payload.decision,
            "category": item.get("category"),
            "confidence": item.get("confidence", 0),
        }
        action_record = format_action(human_decision_record, content)
        action_record["decided_by"] = "human_moderator"
        enforcement_result = await enforce(action_record)

    return {
        "status": "resolved",
        "review_queue_id": review_id,
        "feedback_id": feedback_id,
        "enforcement_result": enforcement_result,
    }
