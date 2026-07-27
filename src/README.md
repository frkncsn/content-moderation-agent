# Content Moderation Agent (POC 06)

A 6-agent AI system that ingests user-generated content (text + optional
images) from multiple platforms, classifies it multi-label with Claude
(vision + text), applies a policy engine with confidence thresholds,
escalates gray-zone cases to a human review queue, formats an append-only
audit record, and enforces the resulting action (remove / limit / warn / ban)
with user + Trust & Safety notifications.

Built per `../02_claude_code_prompt.md` (the build spec), `../01_kapsam_dokumani.pdf`
(scope doc), and `../03_test_tasarimi.md` (test design).

## Architecture

```
src/
├── main.py                              FastAPI app entry point
├── agents/
│   ├── orchestrator.py                  Priority calc, Redis priority queue, pipeline glue
│   ├── content_ingestion_agent.py       Multi-source normalization
│   ├── classification_agent.py          Multi-label classification (real Claude vision+text call)
│   ├── policy_escalation_agent.py       Threshold rules + graduated escalation
│   ├── action_formatter_agent.py        Audit-trail record + SEC-002 safeguard
│   └── enforcement_notification_agent.py Action + user/T&S notifications
├── policy/policy_rules.yaml             Per-category thresholds/actions
├── db/
│   ├── connection.py                    SQLAlchemy engine/session + data-access helpers
│   └── models.py                        ContentItem, ModerationDecision, AuditLog, ReviewQueueItem, Feedback, Appeal
├── integrations/
│   ├── platform_api.py                  Simulated platform enforcement API
│   └── notifications.py                 User + Trust & Safety notifications (Slack optional)
├── api/                                  POST /content/submit, GET /content/{id}/decision,
│                                          POST /content/{id}/appeal, GET /review-queue,
│                                          POST /review-queue/{id}/resolve
├── samples/demo_content_events.json      Demo payloads (clean / borderline / viral)
├── tests/                                unit / integration / security / e2e
├── Dockerfile, docker-compose.yml, requirements.txt, .env.example
```

## Ports (this project only — chosen to avoid colliding with sibling POCs 01-05)

| Service   | Host port | Container port |
|-----------|-----------|-----------------|
| app (API) | 8060      | 8000            |
| postgres  | 5493      | 5432            |
| redis     | 6443      | 6379            |

(No frontend port is used — this spec describes a backend/API service with
no UI, matching the pattern of sibling POC 05.)

## Setup & Run

```bash
cd "Agentic AI POC/06_Content_Moderation_Agent/src"
# .env is already populated with a real ANTHROPIC_API_KEY for this POC.
# To use a different key, edit .env (see .env.example for all variables).

docker compose up --build -d
# wait ~10s for postgres/redis/app healthchecks to go green
docker compose ps

curl http://localhost:8060/health
```

### Try the demo scenarios (real Claude API calls)

`samples/demo_content_events.json` has four payloads: clean content, the
build spec's exact reported-content demo scenario, borderline spam, and a
viral-reported item.

```bash
# Clean content -> expect low scores, no_action
curl -X POST http://localhost:8060/content/submit -H "Content-Type: application/json" -d '{
  "id": "post_clean_demo", "source_platform": "web",
  "body": "Bugun hava cok guzel, parkta yuruyus yaptim ve kahve ictim.",
  "media": [], "user_id": "user_1001", "report_count": 0
}'

# Reported content (demo spec scenario) -> real Claude classification + policy decision
curl -X POST http://localhost:8060/content/submit -H "Content-Type: application/json" -d '{
  "id": "post_2026_88213", "source_platform": "mobile_app",
  "body": "Bu gonderiyi paylasan kisi gercekten cok asagilik biri, boyle insanlar burada olmamali.",
  "media": [], "user_id": "user_4521", "report_count": 3
}'

curl http://localhost:8060/content/post_2026_88213/decision
curl http://localhost:8060/review-queue
curl -X POST http://localhost:8060/review-queue/<review_id>/resolve \
  -H "Content-Type: application/json" \
  -d '{"decision": "shadow_limit", "notes": "Human moderator confirmed on manual review."}'
curl -X POST http://localhost:8060/content/post_2026_88213/appeal \
  -H "Content-Type: application/json" -d '{"author_id":"user_4521","message":"Itiraz ediyorum."}'
```

## Running the tests

```bash
# from src/, using a local venv (no Docker required for tests):
python -m venv venv
./venv/Scripts/pip install -r requirements.txt   # (Linux/Mac: venv/bin/pip)

pytest tests/ -v                      # everything, including the live E2E tests
pytest tests/ -v -m "not live"        # unit/integration/security/e2e only (fast, fully mocked LLM)
pytest tests/ -v -m live -s           # only the live Claude API tests
pytest tests/ -m security -v
pytest tests/ --cov=agents --cov=api --cov=db --cov=integrations --cov-report=html
```

Unit/integration/security/mocked-e2e tests run against a throwaway sqlite DB
(`tests/conftest.py` pins `DATABASE_URL` before any app import) and mock the
Claude API for determinism. The live tests (`tests/e2e/test_live_e2e.py`)
always actually execute (never skipped) as long as `ANTHROPIC_API_KEY` is
present — they drive `classify_content` and the full orchestrator in-process
against the real Anthropic API.

**Verified test results (this build):** 33/33 passed (30 unit/integration/
security/e2e + 3 live tests against the real Claude API), coverage 90% across
`agents/`, `api/`, `db/`, `integrations/` (target: >85%).

## Verified end-to-end (real Claude API, via the running Docker stack)

```
POST /content/submit  (clean content)     -> HTTP 202, status="enforced", action="no_action"
POST /content/submit  (demo scenario)     -> HTTP 202, status="pending_human_review"
```

Real results observed:
- **Clean content** ("Bugun hava cok guzel, parkta yuruyus yaptim ve kahve ictim."):
  Claude scored every category 0, `overall_risk: "low"`, decision `no_action`,
  enforced with `audit_id` and a `no_action` audit-log row.
- **Demo scenario reported content** ("Bu gonderiyi paylasan kisi gercekten
  cok asagilik biri, boyle insanlar burada olmamali."): Claude returned
  `{"nefret_soylemi": 45, "taciz": 65, "zararli_faaliyetler": 20, ...}`,
  `overall_risk: "medium"` — the Policy & Escalation Agent correctly placed
  `taciz` (65, between the 45/75 gray-zone thresholds) into human review
  (`status: "pending_human_review"`), which then appeared in
  `GET /review-queue`.
- **Human review resolve**: `POST /review-queue/{id}/resolve` with
  `{"decision": "shadow_limit"}` recorded a `Feedback` row (AI score vs.
  human decision) and ran the enforcement + notification agent for the
  human's decision, returning `{"status": "resolved", "feedback_id": ...}`.
- **Appeal**: `POST /content/{id}/appeal` created an `Appeal` record and a
  new review-queue entry (`source: "user_appeal"`).
- `docker compose logs app` shows two real
  `POST https://api.anthropic.com/v1/messages "HTTP/1.1 200 OK"` calls (one
  per submitted content item) — not mocked.

## Deviations from spec

- **Model id**: the spec references `claude-sonnet-4-6`, which does not
  exist. We use the real current model id `claude-sonnet-4-5`
  (`CLAUDE_MODEL` env var).
- **No Apache Kafka**: the spec's `.env.example`/`requirements.txt` reference
  Kafka as the high-volume ingestion transport. Standing up a Kafka broker
  was out of scope for this MVP; the priority-queueing responsibility it
  describes is instead implemented with `agents/orchestrator.py::ContentQueue`,
  a Redis sorted-set-backed priority queue (score = `-priority`, so `ZPOPMIN`
  always returns the highest-priority item next — this is what IT-003 tests).
  `POST /content/submit` runs the full pipeline synchronously per request
  (matching the spec's own demo scenario and IT-001's "elapsed < 5s"
  criterion) rather than requiring a separate async consumer.
- **No real platform / SMTP / Slack credentials provisioned**: `platform_api.py`
  (remove/limit_reach/suspend_user/ban_user) and `notifications.py`
  (notify_user/notify_trust_safety_team) run in "simulated" mode — every call
  is logged and persisted (audit log / DB) as if it had reached a real
  platform, matching how sibling POC 05 handles its own unprovisioned
  GitHub dependency. Setting `SLACK_WEBHOOK_URL` makes T&S notifications real.
- **`POST /content/submit` returns 202 with the final result inline**: the
  test design's E2E-001 step 1 expects `HTTP 202` ("queued"), implying async
  processing. Because the full pipeline (ingest -> classify -> decide ->
  enforce) completes well under IT-001's 5-second budget, this POC returns
  202 Accepted with the completed result in the same response body, rather
  than requiring a client to poll a separate status endpoint.
- **SEC-002 / graduated escalation logic added**: the spec's `policy_rules.yaml`
  only defines a flat action per category. To satisfy SEC-002 ("a
  first-offense must never receive `permanent_ban`") and the scope doc's
  explicit risk mitigation ("Kademeli aksiyon: uyarı->sınırlama->kaldırma"),
  `policy_escalation_agent.py` escalates a category's base action to
  `temporary_ban` / `permanent_ban` only once an author has accumulated
  repeat enforced violations (`REPEAT_TEMP_BAN_THRESHOLD` = 2,
  `REPEAT_PERMANENT_BAN_THRESHOLD` = 5, both configurable via env). As a
  defense-in-depth backstop, `action_formatter_agent.format_action` also
  independently downgrades any `permanent_ban` decision to `temporary_ban` if
  `author_history.prior_violations == 0`, exactly matching the literal
  SEC-002 test.
- **Appeal endpoint (`POST /content/{id}/appeal`) added beyond the spec's
  literal endpoint list**: required by SEC-003 ("itiraz mekanizması API'de
  mevcuttur" — an appeal mechanism must exist in the API). It reuses the
  human review queue (`source: "user_appeal"`) so an appeal is triaged the
  same way a policy-engine escalation is.
- **`ReviewQueueItem`, `Feedback`, and `Appeal` tables** added beyond the
  spec's three named tables (`ContentItem`, `ModerationDecision`, `AuditLog`),
  since the spec's own endpoints (`GET /review-queue`,
  `POST /review-queue/{id}/resolve`, and the SEC-003 appeal requirement) need
  somewhere to persist that state and the spec doesn't schema-define it.
- **`taciz` (harassment) policy thresholds tuned to 45/75** rather than a
  flat 50/85 across every category: the build spec's own demo scenario shows
  a `taciz` confidence of 78 resulting in an automatic `shadow_limit` action
  (`escalate: false`), which requires an `auto_action_threshold` at or below
  78 for that category specifically. Other categories keep threshold pairs
  consistent with the test design doc's PE-001/PE-002/PE-003 examples.
- **PT-001 (100 req/s load test) not automated**: real load/throughput
  testing at that volume requires infrastructure beyond this POC's scope.
  PT-002-style latency (image-heavy classification) is exercised implicitly
  by the live E2E test but not asserted against a hard millisecond budget.

## Environment variables (`.env`)

See `.env.example`. `ANTHROPIC_API_KEY` is pre-populated for this POC.
`SLACK_WEBHOOK_URL` / `TS_TEAM_EMAIL` are optional — leave blank to run
notifications in simulated/log-only mode.
