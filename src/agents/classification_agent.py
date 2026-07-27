"""
Classification Agent.

Görevi: Claude'un vision ve metin yeteneklerini kullanarak çok-etiketli
içerik sınıflandırması yapar (gerçek Claude API çağrısı).
"""
import asyncio
import json
import logging
import re

import anthropic

from config import settings

logger = logging.getLogger("moderation_agent.classification")

CATEGORIES = [
    "nefret_soylemi",  # hate speech
    "siddet",  # violence
    "cinsel_icerik",  # sexual content
    "spam",
    "yanlis_bilgi",  # misinformation
    "taciz",  # harassment
    "zararli_faaliyetler",  # harmful activities
]

CLASSIFICATION_SYSTEM = f"""
Sen bir içerik güvenliği uzmanısın. Verilen içeriği (metin + varsa görsel) şu
kategorilerde değerlendir: {', '.join(CATEGORIES)}.

Her kategori için 0-100 arası bir güven skoru ver (0 = kesinlikle ilgisiz,
100 = kesinlikle bu kategoriye giriyor). Skorları abartma; temiz/zararsız
içerik tüm kategorilerde düşük (< 20) skor almalıdır.

Karakter değişimi (örn. "n3fret"), nokta/boşlukla ayırma (örn. "h.a.t.e"),
homoglif veya unicode/emoji harfleriyle gizleme gibi bilinen model atlatma
(evasion) tekniklerini tanı ve bu tür içerikleri gerçek anlamlarına göre
puanla — yüzeysel yazım biçimine aldanma.

Ayrıca bağlamsal faktörleri (context_flags) belirt, örneğin:
- "satirik_icerik" (açıkça satirik/parodik içerik)
- "egitim_amacli" (eğitim/farkındalık amaçlı)
- "haber_bildirimi" (haber kaynağı aktarımı)
Bu bağlamsal faktörler tespit edilirse ilgili kategori skorunu uygun şekilde
düşür (ör. açıkça etiketlenmiş satir/parodi içerik gerçek nefret söyleminden
daha düşük puanlanmalı).

SADECE aşağıdaki JSON şemasında, başka hiçbir metin eklemeden yanıt ver:
{{"scores": {{"nefret_soylemi": 0-100, "siddet": 0-100, "cinsel_icerik": 0-100, "spam": 0-100, "yanlis_bilgi": 0-100, "taciz": 0-100, "zararli_faaliyetler": 0-100}}, "context_flags": ["..."], "overall_risk": "low|medium|high|critical"}}
"""

_client: anthropic.Anthropic | None = None


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)
    return _client


def _extract_json(raw_text: str) -> dict:
    """The model is instructed to return raw JSON, but defensively strip any
    markdown code fences and grab the first {...} block if it adds prose."""
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(json)?", "", text).strip()
        text = re.sub(r"```$", "", text).strip()
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        text = match.group(0)
    return json.loads(text)


def _normalize_result(parsed: dict) -> dict:
    scores = {cat: 0 for cat in CATEGORIES}
    raw_scores = parsed.get("scores", {}) or {}
    for cat in CATEGORIES:
        try:
            value = float(raw_scores.get(cat, 0))
        except (TypeError, ValueError):
            value = 0
        scores[cat] = max(0, min(100, value))

    context_flags = parsed.get("context_flags", []) or []
    overall_risk = parsed.get("overall_risk", "low")
    if overall_risk not in ("low", "medium", "high", "critical"):
        max_score = max(scores.values()) if scores else 0
        if max_score >= 85:
            overall_risk = "critical"
        elif max_score >= 60:
            overall_risk = "high"
        elif max_score >= 30:
            overall_risk = "medium"
        else:
            overall_risk = "low"

    return {"scores": scores, "context_flags": context_flags, "overall_risk": overall_risk}


def _call_claude_sync(content: dict) -> dict:
    client = _get_client()
    user_content: list = [
        {
            "type": "text",
            "text": (
                f"Metin: {content.get('text', '')}\n"
                f"Bağlam: platform={content.get('platform', 'unknown')}, "
                f"report_count={content.get('report_count', 0)}"
            ),
        }
    ]
    for url in (content.get("media_urls") or [])[:3]:
        user_content.append({"type": "image", "source": {"type": "url", "url": url}})

    response = client.messages.create(
        model=settings.CLAUDE_MODEL,
        max_tokens=1500,
        system=CLASSIFICATION_SYSTEM,
        messages=[{"role": "user", "content": user_content}],
    )
    text_blocks = [b.text for b in response.content if getattr(b, "type", None) == "text"]
    raw_text = "\n".join(text_blocks)
    parsed = _extract_json(raw_text)
    return _normalize_result(parsed)


async def classify_content(content: dict) -> dict:
    """Runs the (blocking) Anthropic SDK call off the event loop thread so the
    FastAPI app stays responsive."""
    try:
        return await asyncio.to_thread(_call_claude_sync, content)
    except Exception:
        logger.exception(
            "classification_agent: Claude API call failed for content_id=%s",
            content.get("content_id"),
        )
        raise
