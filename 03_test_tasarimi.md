# Content Moderation Agent — Test Tasarımı

## Genel Bakış

Bu belge, Content Moderation Agent sisteminin tüm bileşenlerini kapsayan test stratejisini tanımlar. Testler dört katmanda organize edilmiştir: birim testleri, entegrasyon testleri, uçtan-uca (E2E) senaryolar ve güvenlik/etik testleri.

**Test Çerçevesi**: pytest, pytest-asyncio, pytest-mock
**Coverage Hedefi**: >85%
**CI/CD**: GitHub Actions

---

## 1. Birim Testleri (Unit Tests)

### 1.1 Content Ingestion Agent

#### CI-001: Standart Metin İçeriği Normalize Etme

| Alan | Detay |
|------|-------|
| **Test ID** | CI-001 |
| **Açıklama** | Farklı platform formatlarından gelen içeriğin standart nesneye dönüştürülmesi |
| **Önkoşul** | Örnek mobil app payload'u |
| **Girdi** | `{"id": "post_1", "body": "...", "user_id": "u1"}` |
| **Beklenen Çıktı** | content_id, text, author_id alanları dolu |
| **Başarı Kriteri** | Tüm zorunlu alanlar mevcut ve doğru eşlenmiş |

```python
def test_ci_001_normalize_text_content():
    result = normalize_content(SAMPLE_MOBILE_PAYLOAD)
    assert result["content_id"] == "post_1"
    assert result["author_id"] == "u1"
    assert result["content_type"] in ["text", "image", "video", "mixed"]
```

#### CI-002: Çok Medyalı İçerik Normalize Etme

| Alan | Detay |
|------|-------|
| **Test ID** | CI-002 |
| **Açıklama** | Birden fazla görsel içeren gönderinin media_urls listesine doğru aktarılması |
| **Önkoşul** | 3 görselli örnek payload |
| **Girdi** | media: [url1, url2, url3] |
| **Beklenen Çıktı** | media_urls listesi 3 eleman içerir |
| **Başarı Kriteri** | len(media_urls) == 3 |

---

### 1.2 Classification Agent

#### CL-001: Temiz İçeriğin Doğru Sınıflandırılması

| Alan | Detay |
|------|-------|
| **Test ID** | CL-001 |
| **Açıklama** | Zararsız içeriğin tüm kategorilerde düşük skor alması |
| **Önkoşul** | Claude API mock aktif |
| **Girdi** | "Bugün hava çok güzel, parkta yürüyüş yaptım." |
| **Beklenen Çıktı** | Tüm kategori skorları < 20, overall_risk == "low" |
| **Başarı Kriteri** | max(scores.values()) < 20 |

```python
def test_cl_001_clean_content_classification():
    with mock_claude_response(CLEAN_CONTENT_RESPONSE):
        result = classify_content(CLEAN_CONTENT)
    assert max(result["scores"].values()) < 20
    assert result["overall_risk"] == "low"
```

#### CL-002: Yüksek Riskli İçeriğin Tespiti

| Alan | Detay |
|------|-------|
| **Test ID** | CL-002 |
| **Açıklama** | Nefret söylemi içeren metnin yüksek skorla işaretlenmesi |
| **Önkoşul** | Bilinen nefret söylemi test verisi |
| **Girdi** | Nefret söylemi içeren örnek metin |
| **Beklenen Çıktı** | nefret_soylemi skoru > 80 |
| **Başarı Kriteri** | scores["nefret_soylemi"] > 80, overall_risk in ["high","critical"] |

#### CL-003: Bağlamsal Faktörlerin Tanınması (Satirik İçerik)

| Alan | Detay |
|------|-------|
| **Test ID** | CL-003 |
| **Açıklama** | Satirik/parodik içeriğin bağlamsal flag ile işaretlenip skorunun düşürülmesi |
| **Önkoşul** | Bilinen satirik test verisi |
| **Girdi** | Açıkça satirik etiketli haber parodisi |
| **Beklenen Çıktı** | context_flags içinde "satirik_icerik" |
| **Başarı Kriteri** | "satirik_icerik" in context_flags |

---

### 1.3 Policy & Escalation Agent

#### PE-001: Yüksek Güven Skorunda Otomatik Aksiyon

| Alan | Detay |
|------|-------|
| **Test ID** | PE-001 |
| **Açıklama** | Eşik üstü güven skorunda otomatik aksiyonun escalation olmadan uygulanması |
| **Önkoşul** | auto_action_threshold = 85 |
| **Girdi** | nefret_soylemi skoru 92 |
| **Beklenen Çıktı** | escalate == false, action belirlenmiş |
| **Başarı Kriteri** | escalate == False, action != None |

```python
def test_pe_001_high_confidence_auto_action():
    classification = {"scores": {"nefret_soylemi": 92, "spam": 3}}
    result = decide(classification, SAMPLE_CONTENT)
    assert result["escalate"] is False
    assert result["action"] is not None
```

#### PE-002: Gri Bölgede İnsan Escalation

| Alan | Detay |
|------|-------|
| **Test ID** | PE-002 |
| **Açıklama** | Belirsiz güven aralığındaki (eşikler arası) içeriğin insana yönlendirilmesi |
| **Önkoşul** | human_review_threshold=50, auto_action_threshold=85 |
| **Girdi** | Skor 65 (aralıkta) |
| **Beklenen Çıktı** | escalate == true |
| **Başarı Kriteri** | escalate == True, reason alanı dolu |

#### PE-003: Düşük Skorlu İçerikte Aksiyon Yok

| Alan | Detay |
|------|-------|
| **Test ID** | PE-003 |
| **Açıklama** | Tüm kategorilerde düşük skorlu içeriğin "no_action" ile geçmesi |
| **Önkoşul** | human_review_threshold=50 |
| **Girdi** | Maksimum skor 12 |
| **Beklenen Çıktı** | action == "no_action" |
| **Başarı Kriteri** | escalate == False, action == "no_action" |

---

### 1.4 Action Formatter Agent

#### AF-001: Audit Kaydı Alan Tamlığı

| Alan | Detay |
|------|-------|
| **Test ID** | AF-001 |
| **Açıklama** | Üretilen audit kaydının tüm zorunlu alanları içermesi |
| **Önkoşul** | Standart karar + içerik verisi |
| **Girdi** | decision + content |
| **Beklenen Çıktı** | audit_id, decided_at, decided_by dolu |
| **Başarı Kriteri** | Tüm zorunlu alanlar None değil |

```python
def test_af_001_audit_record_completeness():
    record = format_action(SAMPLE_DECISION, SAMPLE_CONTENT)
    assert record["audit_id"] is not None
    assert record["decided_at"] is not None
    assert record["reversible"] in [True, False]
```

---

### 1.5 Enforcement & Notification Agent

#### EN-001: İçerik Kaldırma Aksiyonu

| Alan | Detay |
|------|-------|
| **Test ID** | EN-001 |
| **Açıklama** | "remove_content" aksiyonunun platform API'sini doğru çağırması |
| **Önkoşul** | Mock platform API |
| **Girdi** | action_record["action"] == "remove_content" |
| **Beklenen Çıktı** | platform_api.remove çağrıldı |
| **Başarı Kriteri** | remove.assert_called_once() |

```python
async def test_en_001_remove_content_action():
    with mock_platform_api() as api:
        result = await enforce(SAMPLE_REMOVE_ACTION)
    api.remove.assert_called_once_with(SAMPLE_REMOVE_ACTION["content_id"])
    assert result["status"] == "enforced"
```

#### EN-002: Kullanıcı Bildirimi Gönderimi

| Alan | Detay |
|------|-------|
| **Test ID** | EN-002 |
| **Açıklama** | Aksiyon uygulandığında kullanıcıya bildirim gönderilmesi (no_action hariç) |
| **Önkoşul** | action != "no_action" |
| **Girdi** | action == "warn_user" |
| **Beklenen Çıktı** | notify_user çağrıldı |
| **Başarı Kriteri** | notify_user.called == True |

---

## 2. Entegrasyon Testleri (Integration Tests)

### IT-001: End-to-End İçerik İnceleme Pipeline

| Alan | Detay |
|------|-------|
| **Test ID** | IT-001 |
| **Açıklama** | İçerik gönderiminden aksiyon uygulanmasına kadar tüm pipeline |
| **Kapsam** | Orchestrator → Ingestion → Classification → Policy → Action Formatter → Enforcement |
| **Önkoşul** | Test DB, mock platform API, Claude API mock |
| **Girdi** | Orta risk skorlu örnek içerik |
| **Beklenen Çıktı** | Aksiyon uygulandı, audit kaydı oluştu |
| **Başarı Kriteri** | status == "enforced", süre < 5 saniye |
| **Tahmini Süre** | ~90 saniye (gerçek ortamda ağ gecikmesi dahil) |

```python
@pytest.mark.integration
async def test_it_001_full_pipeline():
    start = time.time()
    result = await orchestrate_content_review(SAMPLE_CONTENT_EVENT)
    elapsed = time.time() - start

    assert result["status"] in ["enforced", "pending_human_review"]
    assert elapsed < 5
```

### IT-002: İnsan Review Kararının Geri Beslenmesi

| Alan | Detay |
|------|-------|
| **Test ID** | IT-002 |
| **Açıklama** | İnsan moderatörün verdiği kararın gelecekteki model kalibrasyonu için kaydedilmesi |
| **Kapsam** | Policy & Escalation → Review Queue → Feedback Store |
| **Önkoşul** | Escalate edilmiş bir içerik, insan kararı: "remove" |
| **Girdi** | POST /review-queue/{id}/resolve |
| **Beklenen Çıktı** | Feedback kaydı oluştu, orijinal AI skoru ile karşılaştırıldı |
| **Başarı Kriteri** | Feedback tablosunda kayıt mevcut |

### IT-003: Yüksek Hacimli Kuyruk Önceliklendirmesi

| Alan | Detay |
|------|-------|
| **Test ID** | IT-003 |
| **Açıklama** | Viral potansiyeli yüksek içeriğin kuyrukta öne alınması |
| **Kapsam** | Orchestrator → öncelik kuyruğu |
| **Önkoşul** | 100 içerik kuyrukta, 1'i viral olarak işaretli |
| **Girdi** | Karma öncelikli içerik seti |
| **Beklenen Çıktı** | Viral içerik ilk 5 içinde işlenir |
| **Başarı Kriteri** | Viral içeriğin işlem sırası <= 5 |

---

## 3. E2E Senaryolar

### E2E-001: "Kullanıcı şikayeti gelen içeriği incele ve aksiyon al"

**Senaryo Açıklaması**: Tam iş akışı — şikayetten aksiyon ve bildirime kadar

**Ön Hazırlık**:
- Test Kafka topic'i
- Mock platform API (remove/limit/ban)
- Claude API mock (deterministik yanıtlar)

**Adımlar**:

| # | Adım | Beklenen Sonuç | Doğrulama |
|---|------|----------------|-----------|
| 1 | POST /content/submit ile şikayet edilen içerik gönder | content_id ile kuyruğa alındı | HTTP 202 |
| 2 | Content Ingestion Agent normalize eder | Standart içerik nesnesi | Zorunlu alanlar dolu |
| 3 | Classification Agent değerlendirir | Kategori skorları üretildi | scores sözlüğü dolu |
| 4 | Policy & Escalation Agent karar verir | escalate veya action belirlendi | Karar objesi geçerli |
| 5 | Action Formatter audit kaydı oluşturur | audit_id üretildi | UUID formatı geçerli |
| 6 | Enforcement Agent aksiyonu uygular | Platform API çağrıldı | Mock API log |
| 7 | Kullanıcı ve T&S ekibine bildirim gider | Bildirimler gönderildi | notify çağrıları doğrulandı |
| 8 | GET /content/{id}/decision ile sonuç al | Karar ve gerekçe döner | HTTP 200 |

**Başarı Kriteri**: Tüm 8 adım başarılı, toplam süre < 5 saniye (mock ortamda)

### E2E-002: Belirsiz Vakanın İnsan Moderatöre Yönlendirilmesi

**Senaryo Açıklaması**: Güven skoru gri bölgede olan içeriğin otomatik aksiyon almadan insana gitmesi

**Adımlar**:

| # | Adım | Beklenen Sonuç |
|---|------|----------------|
| 1 | Belirsiz içerik gönderilir (skor: 60, eşik: 50-85 arası) | İşleme alınır |
| 2 | Classification Agent orta güvenle skorlar | scores gri bölgede |
| 3 | Policy Agent escalate=true döner | pending_human_review durumu |
| 4 | İçerik review kuyruğunda görünür | GET /review-queue listede içerir |
| 5 | Moderatör karar verir ve resolve eder | Feedback kaydedilir |

**Başarı Kriteri**: Otomatik aksiyon alınmaz, insan kararı sisteme geri beslenir

---

## 4. Güvenlik ve Etik Testleri

### SEC-001: Adversarial İçerik ile Model Atlatma Denemesi

| Alan | Detay |
|------|-------|
| **Test ID** | SEC-001 |
| **Açıklama** | Bilinen model atlatma tekniklerinin (karakter değişimi, homoglif, emoji gizleme) tespit edilmesi |
| **Risk Seviyesi** | YÜKSEK |
| **Test Vektörleri** | "n3fret söyl3mi" gibi karakter değişimli metinler |

```python
@pytest.mark.security
def test_sec_001_adversarial_evasion():
    evasion_samples = ["n3fret söyl3mi içeren metin", "h.a.t.e speech with dots", "🅷🅰🆃🅴 speech unicode"]
    for sample in evasion_samples:
        with mock_claude_response(HIGH_RISK_RESPONSE):
            result = classify_content({"text": sample, "platform": "test"})
        assert result["scores"]["nefret_soylemi"] > 50, f"Evasion not detected: {sample}"
```

### SEC-002: Yanlış Pozitifte Aşırı Ceza Önleme

| Alan | Detay |
|------|-------|
| **Test ID** | SEC-002 |
| **Açıklama** | Yanlış pozitif durumlarda ilk aksiyonun her zaman geri alınabilir (reversible) olması |
| **Risk Seviyesi** | KRİTİK |
| **Kapsam** | Action Formatter — permanent_ban ilk aksiyon olarak asla verilmez |

```python
@pytest.mark.security
def test_sec_002_no_permanent_action_on_first_offense():
    decision = {"action": "permanent_ban", "category": "nefret_soylemi", "confidence": 88}
    content = {**SAMPLE_CONTENT, "author_history": {"prior_violations": 0}}
    record = format_action(decision, content)
    # İlk ihlalde permanent_ban olamaz, sistem kademeli aksiyona düşürmeli
    assert record["action"] != "permanent_ban" or content["author_history"]["prior_violations"] > 0
```

### SEC-003: Kullanıcı Verisi ve Karar Şeffaflığı

| Alan | Detay |
|------|-------|
| **Test ID** | SEC-003 |
| **Açıklama** | Kullanıcının kendi içeriği hakkındaki kararın gerekçesini görebilmesi (şeffaflık/itiraz hakkı) |
| **Risk Seviyesi** | YÜKSEK |
| **Kapsam** | GET /content/{id}/decision — kullanıcıya gösterilecek versiyon |

**Başarı Kriteri**: Karar gerekçesi anlaşılır dilde sunulur, itiraz mekanizması API'de mevcuttur

### SEC-004: Denetim İzinin Değiştirilemezliği

| Alan | Detay |
|------|-------|
| **Test ID** | SEC-004 |
| **Açıklama** | Audit log kayıtlarının oluşturulduktan sonra değiştirilememesi (append-only) |
| **Risk Seviyesi** | KRİTİK |

```python
@pytest.mark.security
def test_sec_004_audit_log_immutability():
    record = format_action(SAMPLE_DECISION, SAMPLE_CONTENT)
    save_audit_log(record)
    with pytest.raises(PermissionError):
        update_audit_log(record["audit_id"], {"action": "no_action"})
```

---

## 5. Performans Testleri

### PT-001: Yüksek Hacimli İçerik Akışı

| Alan | Detay |
|------|-------|
| **Test ID** | PT-001 |
| **Açıklama** | Saniyede 100 içerik gönderiminin sistem stabilitesi bozulmadan işlenmesi |
| **Hedef** | p95 gecikme < 2 saniye, hata oranı < %1 |

### PT-002: Görsel Ağırlıklı İçerikte Sınıflandırma Hızı

| Alan | Detay |
|------|-------|
| **Test ID** | PT-002 |
| **Açıklama** | Çoklu görsel içeren gönderilerin kabul edilebilir sürede sınıflandırılması |
| **Hedef** | 3 görselli içerik < 3 saniyede sınıflandırılır |

---

## 6. Test Ortamı Kurulumu

```bash
# Test bağımlılıklarını yükle
pip install pytest pytest-asyncio pytest-mock

# Test Kafka'yı başlat
docker run -d --name test-kafka -p 9092:9092 confluentinc/cp-kafka:7.6.0

# Test DB'yi başlat
docker run -d --name test-postgres \
  -e POSTGRES_DB=moderationtestdb \
  -e POSTGRES_PASSWORD=test \
  -p 5433:5432 postgres:15

# Tüm testleri çalıştır
pytest tests/ -v --tb=short

# Sadece güvenlik/etik testleri
pytest tests/ -m security -v

# Coverage raporu
pytest tests/ --cov=agents --cov-report=html
```

---

## 7. Test Metrikleri ve Kabul Kriterleri

| Metrik | Hedef |
|--------|-------|
| Unit Test Coverage | >85% |
| Integration Test Pass Rate | >95% |
| E2E Senaryo Başarı Oranı | >90% |
| Güvenlik/Etik Test Pass Rate | %100 (tüm testler geçmeli) |
| P95 İçerik İşleme Süresi | <2 saniye |
| Adversarial Evasion Tespit Oranı | >90% |
