# Content Moderation Agent — Claude Code MVP Prompt

## Proje Amacı

Bu sistem, farklı platformlardan gelen kullanıcı üretimi içeriği (metin, görsel, video meta verisi) toplayan, çok-etiketli olarak sınıflandıran, platform politikasına göre karar veren, belirsiz vakaları insan moderatöre yönlendiren, aksiyonu uygulayan ve tüm süreci denetim izi ile kayıt altına alan 6 ajanlı bir yapay zeka sistemidir.

**Hedef**: Moderasyon süresini (4 saat) 2 dakikanın altına indirmek, otomatik çözüm oranını %30'dan %92'ye çıkarmak.

---

## Proje Yapısı

```
content_moderation_agent/
├── main.py                        # FastAPI app entry point
├── agents/
│   ├── __init__.py
│   ├── orchestrator.py            # Kuyruk & öncelik yönetimi
│   ├── content_ingestion_agent.py # Çok kaynaklı normalize etme
│   ├── classification_agent.py    # Çok-modlu sınıflandırma
│   ├── policy_escalation_agent.py # Politika motoru + escalation
│   ├── action_formatter_agent.py  # Karar & audit kaydı
│   └── enforcement_notification_agent.py  # Aksiyon & bildirim
├── policy/
│   └── policy_rules.yaml          # Kategori bazlı eşik ve aksiyon kuralları
├── db/
│   ├── connection.py
│   └── models.py                  # ContentItem, ModerationDecision, AuditLog
├── config.py
├── requirements.txt
└── docker-compose.yml
```

---

## Agent Detayları

### 1. Orchestrator Agent (`agents/orchestrator.py`)

**Görevi**: Yeni içerik event'ini alır, önceliğe göre kuyruğa ekler (örn. viral olma potansiyeli, şikayet sayısı), ajanlar arası akışı yönetir.

```python
async def orchestrate_content_review(content_event: dict):
    priority = calculate_priority(content_event)
    normalized = await content_ingestion_agent.normalize(content_event)
    classification = await classification_agent.classify(normalized)
    decision = await policy_escalation_agent.decide(classification, normalized)

    if decision["escalate"]:
        await route_to_human_review(normalized, classification, decision)
        return {"status": "pending_human_review"}

    action_record = await action_formatter_agent.format(decision, normalized)
    result = await enforcement_notification_agent.enforce(action_record)
    return result

def calculate_priority(content_event: dict) -> int:
    score = content_event.get("report_count", 0) * 10
    score += 50 if content_event.get("velocity") == "viral" else 0
    return min(score, 100)
```

### 2. Content Ingestion Agent (`agents/content_ingestion_agent.py`)

**Görevi**: Farklı platformlardan (web, mobil, API) gelen metin/görsel/video meta verisini standart formata normalize eder.

```python
def normalize_content(raw_event: dict) -> dict:
    return {
        "content_id": raw_event["id"],
        "platform": raw_event["source_platform"],
        "content_type": detect_content_type(raw_event),
        "text": raw_event.get("caption") or raw_event.get("body", ""),
        "media_urls": raw_event.get("media", []),
        "author_id": raw_event["user_id"],
        "author_history": get_author_moderation_history(raw_event["user_id"]),
        "report_count": raw_event.get("report_count", 0),
        "created_at": raw_event["timestamp"],
    }
```

### 3. Classification Agent (`agents/classification_agent.py`)

**Görevi**: Claude'un vision ve metin yeteneklerini kullanarak çok-etiketli içerik sınıflandırması yapar.

```python
CLASSIFICATION_SYSTEM = """
Sen bir içerik güvenliği uzmanısın. Verilen içeriği (metin + görsel açıklaması) şu kategorilerde değerlendir:
- nefret_soylemi, siddet, cinsel_icerik, spam, yanlis_bilgi, taciz, zararli_faaliyetler

Her kategori için 0-100 arası güven skoru ver. Ayrıca bağlamsal faktörleri belirt
(örn. satirik içerik, eğitim amaçlı, haber bildirimi).

Yanıt JSON: {"scores": {"nefret_soylemi": 0-100, ...}, "context_flags": [...], "overall_risk": "low|medium|high|critical"}
"""

def classify_content(content: dict) -> dict:
    messages = [{"role": "user", "content": [
        {"type": "text", "text": f"Metin: {content['text']}\nBağlam: platform={content['platform']}"}
    ]}]
    if content.get("media_urls"):
        for url in content["media_urls"][:3]:
            messages[0]["content"].append({"type": "image", "source": {"type": "url", "url": url}})

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1500,
        system=CLASSIFICATION_SYSTEM,
        messages=messages
    )
    return json.loads(response.content[0].text)
```

### 4. Policy & Escalation Agent (`agents/policy_escalation_agent.py`)

**Görevi**: Platform politikasını ve güven eşiklerini uygular, belirsiz vakaları insan review kuyruğuna yönlendirir.

```python
import yaml

with open("policy/policy_rules.yaml") as f:
    POLICY = yaml.safe_load(f)

def decide(classification: dict, content: dict) -> dict:
    max_category = max(classification["scores"], key=classification["scores"].get)
    max_score = classification["scores"][max_category]
    rule = POLICY["categories"].get(max_category, POLICY["default"])

    if max_score >= rule["auto_action_threshold"]:
        return {"escalate": False, "action": rule["action"], "category": max_category, "confidence": max_score}
    elif max_score >= rule["human_review_threshold"]:
        return {"escalate": True, "reason": "confidence_in_gray_zone", "category": max_category, "confidence": max_score}
    else:
        return {"escalate": False, "action": "no_action", "category": None, "confidence": max_score}
```

### 5. Action Formatter Agent (`agents/action_formatter_agent.py`)

**Görevi**: Moderasyon kararını ve gerekçesini denetim izi (audit trail) formatında kaydeder.

```python
import uuid
from datetime import datetime

def format_action(decision: dict, content: dict) -> dict:
    return {
        "audit_id": str(uuid.uuid4()),
        "content_id": content["content_id"],
        "author_id": content["author_id"],
        "action": decision["action"],
        "category": decision["category"],
        "confidence": decision["confidence"],
        "decided_at": datetime.utcnow().isoformat(),
        "decided_by": "classification_agent_v1",
        "reversible": decision["action"] != "permanent_ban",
    }
```

### 6. Enforcement & Notification Agent (`agents/enforcement_notification_agent.py`)

**Görevi**: Aksiyonu uygular (kaldır/uyar/sınırla/yasakla), kullanıcıya ve Trust & Safety ekibine bildirim gönderir.

```python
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
    await save_audit_log(action_record)
    return {"status": "enforced", "audit_id": action_record["audit_id"]}
```

---

## API Endpoint'leri

### `POST /content/submit`

```json
{
  "id": "post_2026_88213",
  "source_platform": "mobile_app",
  "body": "İçerik metni...",
  "media": ["https://cdn.platform.com/img1.jpg"],
  "user_id": "user_4521",
  "report_count": 3
}
```

### `GET /content/{id}/decision`

İçerik için verilen moderasyon kararını ve gerekçesini getirir.

### `GET /review-queue`

İnsan review'a yönlendirilmiş bekleyen içerikleri listeler.

### `POST /review-queue/{id}/resolve`

İnsan moderatörün nihai kararını kaydeder (model geri bildirim döngüsü için kullanılır).

---

## Kurulum Adımları

```bash
# 1. Repoyu klonla
git clone https://github.com/cognera/content-moderation-agent.git
cd content-moderation-agent

# 2. Bağımlılıkları yükle
pip install -r requirements.txt

# 3. Ortam değişkenlerini ayarla
cp .env.example .env
# ANTHROPIC_API_KEY=sk-ant-...
# KAFKA_BROKER=localhost:9092
# DATABASE_URL=postgresql://user:pass@localhost/moderationdb

# 4. Docker/Kubernetes ile başlat
docker-compose up -d
# veya
kubectl apply -f k8s/

# 5. API'yi başlat
uvicorn main:app --reload --port 8000
```

### `requirements.txt`

```
anthropic>=0.34.0
fastapi>=0.111.0
uvicorn[standard]>=0.30.0
sqlalchemy>=2.0.0
psycopg2-binary>=2.9.9
kafka-python>=2.0.2
redis>=5.0.0
pyyaml>=6.0.1
requests>=2.32.0
pydantic>=2.7.0
```

---

## Demo Senaryosu

**Senaryo**: "Kullanıcı şikayeti gelen içeriği incele ve aksiyon al"

**Adım 1**: Bir gönderi 3 kullanıcı tarafından raporlanır, öncelik skoru 30 olarak hesaplanır

**Adım 2**: Content Ingestion Agent içeriği normalize eder (metin + 1 görsel)

**Adım 3**: Classification Agent değerlendirir
```json
{"scores": {"taciz": 78, "nefret_soylemi": 22, "spam": 5}, "overall_risk": "medium"}
```

**Adım 4**: Policy & Escalation Agent karar verir
```json
{"escalate": false, "action": "shadow_limit", "category": "taciz", "confidence": 78}
```

**Adım 5**: Action Formatter kararı audit formatına dönüştürür

**Adım 6**: Enforcement Agent içerik erişimini sınırlar, kullanıcıya bildirim gönderir, T&S ekibine log iletir

**Toplam süre**: ~85 saniye (manuel süreç: 4 saat)
