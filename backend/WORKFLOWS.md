# SyntaxAI backend workflows · blocks 01–17

Apply [20270101165000_campaigns_inbox_and_creative_sessions.sql](supabase/migrations/20270101165000_campaigns_inbox_and_creative_sessions.sql) after the four earlier migrations. Then apply [20270101172500_evidence_and_versioned_memory.sql](supabase/migrations/20270101172500_evidence_and_versioned_memory.sql) once. Next apply [20270101174000_review_policy_delivery_and_outcomes.sql](supabase/migrations/20270101174000_review_policy_delivery_and_outcomes.sql). Then apply [onboarding and ingestion](supabase/migrations/20270101181000_onboarding_ingestion_and_workflow_routing.sql) followed by [monitoring and governance](supabase/migrations/20270101225000_workflow_monitoring_and_governance.sql). Then apply [review integrity and revisions](supabase/migrations/20270102090000_review_integrity_and_revisions.sql). Stop old workers first. Apply the three remaining migrations in order.

1. [20270102100000_delivery_and_measurements.sql](supabase/migrations/20270102100000_delivery_and_measurements.sql)
2. [20270102110000_inbox_campaigns_and_studio.sql](supabase/migrations/20270102110000_inbox_campaigns_and_studio.sql)
3. [20270102120000_media_search_and_governance.sql](supabase/migrations/20270102120000_media_search_and_governance.sql)

The Phase 1 migration returns pending media approvals to `blocked` for fresh review. It preserves sent history. Restart the updated API and worker after all pending migrations. Run FastAPI and the existing worker with the same database. Use `uv run --extra analytics python -m app.worker` for planning, with the media and local extras from [backend setup](README.md) when needed. External source webhooks require their own signing secrets.

Paths below use `/businesses/{business_id}` and a Supabase owner bearer token, unless specified. Assigned members can access their own feedback cases and assigned decisions. `/webhooks/...` routes use signatures. Request and response examples use zero-based indexes. Use the deployed API's `/docs` for interactive requests.

```mermaid
flowchart TD
    CONNECT[Owner connects Instagram] -->|Vault token or static account| IN
    START[01 Owner brief, examples and moodboards] --> CHECK
    IN[Instagram, surveys, store and CRM] --> CHECK{02 Verify identity and input}
    CHECK -->|Duplicate| ACK[Return original receipt]
    CHECK -->|Unverified| DENY[Reject]
    CHECK -->|Unsafe or private hold| J
    J -->|Owner dismisses| CLOSE[Erase held input]
    J -->|Owner replaces text once| AGAIN[Repeat consent, expiry and rate checks]
    AGAIN --> CHECK
    CHECK -->|Accepted| STORE[03 Scoped records, files and retention]
    STORE --> QUEUE[04 Queue job ID and event origin]
    QUEUE -->|Separate priority claim for replies| ROUTE
    QUEUE --> ROUTE{05 Check permissions and route}
    ROUTE -->|Campaign or draft| A
    ROUTE -->|Catalog change| STALE[Flag stale drafts]
    STALE --> U
    ROUTE -->|Owner question| INSIGHTS
    ROUTE -->|Survey or review| FEEDBACK[Classify locally]
    FEEDBACK --> LEARN
    FEEDBACK -->|Complaint, urgent, sensitive or classifier unavailable| CASE[07 Escalate the original feedback job]
    CASE --> U
    U -->|Survey or review| ASSIGN[10 Owner assigns a member]
    ASSIGN --> RESOLVE[Record resolution without sending a reply]
    RESOLVE -->|Retention deadline| ERASE[Erase feedback and resolution]
    ROUTE -->|Measurement| X
    ROUTE -->|Brand direction| START
    A[06 Owner brief + products + events] --> B[Plan variants and score concepts]
    B --> C[Optimize candidate times]
    C --> D{Calendar slot}
    D -->|Paused| E[Wait for owner]
    E --> D
    D -->|Opted in and batch complete| NEXT[Queue next recurring campaign once]
    NEXT --> A
    D -->|Lead time or owner request| F[Prepare post or artwork]
    ROUTE -->|Instagram| H[07 Load customer thread]
    F -->|Carousel| SLIDES
    F -->|Timed footage and voice| VIDEO[Remotion and Piper caption cues]
    VIDEO --> S
    H -->|Non-text DM| K
    H --> I{Local classification}
    I -->|Spam| J[Quarantine]
    I -->|Sensitive, urgent or unavailable| K[Owner takeover]
    I -->|Enquiry or conversation| L[Context and reply options]
    I -->|Buying or booking| M[Flag lead]
    M --> L
    K --> N[Owner reply]
    EDIT -->|Linked Studio actions| O
    O[08 Session feedback and references] --> P[Scoped direction]
    O -->|Explicit lock| Q[Mandatory rule and new brand revision]
    O -->|Explicit remember or forget| P
    O -->|Choices and edits| LEARN
    P --> B
    P --> F
    P --> L
    Q --> POLICY[12 Versioned owner policy]
    POLICY --> P
    POLICY --> S
    POLICY --> V
    F --> S{09 Validation and risk}
    L --> S
    N --> S
    S -->|Sensitive| K
    S -->|Blocked| T
    S -->|Exact verified FAQ| AUTO{Both opt-ins and quota?}
    AUTO -->|Yes| AUTH
    AUTO -->|No| U
    S -->|Standard or owner response| U[10 Owner review and briefing]
    U -->|Reject| T{11 Correction type}
    T -->|General fact| FACT[Save brand fact and read it back]
    T -->|Price, stock or offer| PRODUCT{Product and profile versions current?}
    PRODUCT -->|No| RELOAD[Reject stale correction and reload]
    PRODUCT -->|Yes| CATALOG[Update product and enqueue revision together]
    CATALOG --> STALE
    CATALOG --> REDO
    T -->|Style, tone or reference| CHANGE[Prepare correction and preserve owner edits]
    T -->|Three failed generated revisions| HUMAN[Manual correction]
    CHANGE --> O
    FACT --> REDO[Original post or reply workflow]
    CHANGE --> REDO
    HUMAN --> S
    REDO -->|Caption or reply| S
    REDO -->|Design or reel| EDIT[Append a Studio version and preserve untouched fields]
    REDO -->|Carousel| SLIDES[Revise selected slides and reuse unaffected renders]
    EDIT --> S
    SLIDES --> S
    U -->|Approve text or reply| AUTH[Bind version, media, account, target and time]
    U -->|Media| PREVIEW[09 Inspect exact files and preview images or sampled frames]
    PREVIEW -->|Check failed| T
    PREVIEW --> CONFIRM{Owner confirms files, audio, order and timing?}
    CONFIRM -->|Changed or expired| PREVIEW
    CONFIRM -->|Single-use receipt matches| AUTH
    AUTH --> V{13 Recheck exact authorization}
    V -->|Changed| U
    V -->|Manual, verify file hashes| EXPORT[Owner export in reviewed order]
    V -->|Carousel| CHILD[Prepare ordered child containers]
    CHILD --> PARENT[Prepare one parent and recheck approval]
    PARENT --> SEND
    V -->|One verified file or reply| SEND[Claim one dispatch and send]
    SEND -->|Confirmed| W[Save delivery receipt]
    SEND -->|Timeout| STATUS{Check original container}
    STATUS -->|Published| W
    STATUS -->|Unresolved| VERIFY[Owner verifies platform record]
    VERIFY -->|Confirmed| W
    VERIFY -->|Confirmed failed| FAIL
    STATUS -->|Failed| FAIL
    SEND -->|Confirmed failure| FAIL[Backoff or fresh owner review]
    FAIL --> U
    W --> X[14 Engagement, service and business outcomes]
    U --> TASK[Owner decision or assigned experiment]
    TASK -->|Campaign decision| A
    TASK --> X
    W -->|Optional six-hour sync| SAMPLES[Store cumulative Instagram readings]
    SAMPLES --> DELTA[Separate lifetime and period changes]
    DELTA --> U
    X -->|Briefing and optional queued analysis| U
    I -->|Needs, language and humour reactions| LEARN
    U -->|Approvals and rejections| LEARN
    X -->|Comparable content and linked business results| LEARN
    EXT[Reviews, experiments and external outcomes] --> LEARN
    subgraph Learning[15 Continuous learning and evidence checks]
        LEARN[Normalize observations by stream and scope] --> CLEAN{Independent and attributable?}
        CLEAN -->|No| DROP[Discard duplicates, spam and outliers]
        CLEAN -->|Yes| SCORE[Age evidence and estimate confidence]
        SCORE --> TRUST{Enough consistent evidence?}
        TRUST -->|No| WAIT[Hypothesis or conflict]
        WAIT -->|New evidence or periodic check| LEARN
        TRUST -->|Yes| CONTROL{Owner rule or exclusion?}
        CONTROL -->|Yes| HOLD[Suppress the inferred update]
    end
    Q --> CONTROL
    subgraph Memory[16 Evolving multimodal memory]
        CONTROL -->|No| MERGE[Merge verified guidance with provenance and expiry]
        DIRECT[Direct owner memory and visual examples] --> VERSION
        MERGE --> VERSION[Versioned text and image memory]
        VERSION --> INDEX[EmbeddingGemma and SigLIP when enabled]
        VERSION --> FILTER[Filter by business, task, campaign, expiry and rules]
        LIB[Selected history, images and video frames] --> INDEX
        INDEX --> FILTER
        FILTER --> RANK[Rank examples and counterexamples]
        REMOVE[Owner deletion] -->|Erase versions and suppress pattern| FILTER
    end
    RANK -->|Next draft| P
    RANK -->|Verified performance| C
    RANK --> INSIGHTS[Owner insights]
    INSIGHTS -->|Owner decisions and measured outcomes| EXT
    QUEUE -.-> MON
    U -.-> MON
    SEND -.-> MON
    LEARN -.-> MON
    MON[17 Traces, usage and owner evaluations] --> LIMIT{Within limits?}
    MON --> REPORT[Release quality, drift and access history]
    MON -->|Escalated, failed or uncertain| ALERT[Incident record and optional operator webhook]
    PAUSE --> ALERT
    LIMIT -->|Yes| ACTIVE[Continue]
    LIMIT -->|No| PAUSE[Pause affected task and alert owner]
    PAUSE --> FIX[Investigate and restore settings]
    FIX -->|Owner resumes| ACTIVE
```

## 01 · Data sources and onboarding

Choose one account source per business. Static mappings remain supported. With `MANAGED_INSTAGRAM=true` on both services and Supabase Vault available, an owner can send an existing long-lived Instagram Login token and its expiry as `token` and `expires_at` to `PUT /onboarding/instagram/connection`. The API looks up the account and stores the credential in Vault. `GET /onboarding/instagram/connection` returns managed connection metadata. `DELETE /onboarding/instagram/connection` clears the managed secret. The worker attempts renewal during the final seven days. Reconnect expired or revoked accounts. Initial Meta consent, permissions and token issuance happen outside this API. Never put the token in a frontend environment variable.

1. Open `GET /onboarding` for the profile state, latest selected direction and recent examples. A new brand can go directly to `POST /jobs` with `{"kind":"brand","brief":"Coffee roaster serving students. Explain the beans in plain English."}`. Review the returned suggestion and save the approved profile with `PUT /brand`.
2. For an existing account, connect the account and call `GET /onboarding/instagram`. Page with `?after=` using the previous response's `next_cursor`. Pass the chosen `external_id` and the cursor **used to fetch that page** to `POST /onboarding/instagram/import`. The backend fetches the media from the configured account, keeps a private copy with its caption and available engagement counts, and rejects incomplete carousels. Repeating an import returns the saved example.
3. For other references use `POST /studio/files?label=Packaging` with the raw file and its content type. Link returned IDs in `POST /onboarding/examples` alongside a caption and optional historical metrics. A caption alone also works. Select or exclude examples with `PUT /onboarding/examples/{example_id}?selected=false`. Historical counts stay separate from current outcomes.
4. Send `{"brief":"Compare a label grid with one large photo","count":2}` to `POST /onboarding/directions`. Poll `GET /jobs/{job_id}` until ready. The worker uses up to 12 selected examples, document excerpts and asset labels. An image-capable Groq model sees a contact sheet of up to four selected pictures before proposing 2–4 directions. Pillow combines colours and up to four reference images into previews. Read each board's `preview_id` with `GET /assets/{asset_id}`. Supply the ready job ID as `previous` with the next brief to refine the set.
5. Send `{"palette":0,"layout":1,"wording":0}` to `POST /onboarding/directions/{job_id}/select`. The selection applies to the next brand suggestion and creative context. Changing an existing brand's direction rotates its revision, so older approvals require revalidation.

## 02 · Secure ingestion

The document paths reject suspicious excerpts and redact phone numbers and email addresses before model calls. Inspect held events with `GET /intake/receipts?quarantined=true`. Use `POST /intake/receipts/{receipt_id}/review` with `{"action":"dismiss"}` or `{"action":"reprocess","replacement":"Reviewed text"}`. The owner supplies safe replacement text. A fresh intake checks consent, original age and rate limits. Reprocessing can happen once, grants no FAQ automation and contributes no training votes. The transaction clears the held payload and retains the disposition and receipt link.

Owners can submit `POST /intake`. External sources use the same event schemas at `POST /webhooks/sources/{source_id}`. Instagram keeps its separate Meta signature at `POST /webhooks/instagram`. Set `SOURCE_CONNECTIONS` only on the API if connecting a store, survey service or CRM. Map each source UUID to one business, a unique randomly generated secret of at least 32 bytes and an explicit list of allowed event kinds. Replace every example value below.

```json
{
  "00000000-0000-4000-8000-000000000001": {
    "business_id": "00000000-0000-4000-8000-000000000002",
    "secret": "<replace with a random secret>",
    "kinds": ["product", "outcome", "review_feedback"]
  }
}
```

Sign the exact UTF-8 request bytes. Use the lowercase canonical source UUID and Unix time in whole seconds. Send that time as `X-Timestamp` and the signature below as `X-Signature`. The sender has five minutes of clock tolerance. On retry, refresh the signature and reuse the event ID.

```python
import hashlib, hmac, time

timestamp = str(int(time.time()))
signed = f"{source_id}.{timestamp}.".encode() + raw_body
signature = "sha256=" + hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
```

| Event kind | Fields and behavior |
| --- | --- |
| `product` | Send `event_id`, `occurred_at`, `product_id`, current `updated_at` from `GET /products` and at least one of `stock`, `price` with existing `currency`, or `valid_until`. A stale write returns 409. |
| `outcome` | Use the block 14 outcome fields with a unique `source_id` UUID and `observed_at`. Leave `follow_up` false. Attribute orders or resolved cases to a confirmed delivery or earlier decision when available. Use pseudonymous customer UUIDs. |
| `review_feedback` | Send `event_id`, `occurred_at`, pseudonymous `participant` UUID, `channel` set to `survey` or `review`, `consent` and `text`. Local classification can escalate feedback or quarantine spam. It cannot send a reply. |

Use timezone-aware timestamps. `GET /intake/receipts` lists the latest receipts. Use `?quarantined=true` for intake holds. `GET /intake/receipts/{receipt_id}` links the original receipt to the latest job state. The database commits the checked input, receipt and queue entry together. Duplicate source and event IDs return the original receipt. Rejected signatures and malformed payloads fail before storage.

## 03 · Data isolation and retention

Owner and member access starts with Supabase Auth and business membership. Service-only tables use RLS and explicit grants. File reads check the business and asset path. Memory retrieval filters scope and expiry before ranking. Corrections and deletion are described in blocks 11 and 16.

Read or replace settings using `GET /intake/privacy` and `PUT /intake/privacy`. Defaults allow messages and comments, allow learning from public comments, exclude DMs from learning, retain private input for up to 30 days and accept 15 messages per sender per minute. These defaults apply to new events. Explicitly consented surveys can contribute to learning. The shorter brand or intake retention period wins. The worker clears expired private payloads hourly and retains the receipt for duplicate detection.

Use `PUT /intake/permissions/{participant}` with `{"contact":false,"learning":false}` to withdraw contact permission, cancel pending work and clear matching messages. An in-flight send is checked immediately before dispatch and cleared on a later maintenance pass. A request already sent to Meta cannot be recalled. Setting only learning to false excludes prior matching jobs from the next learning pass.

## 04 · Event queue and workflow triggers

Read `GET /jobs/{job_id}` for the event type, source, timestamp, tenant, attempts and status. The queue holds the job UUID. Workers reload the business record on claim. Customer intake, catalog writes, owner requests, scheduled drafts and performance measurements have distinct origins. A retried job keeps its ID. An owner revision creates a child job.

## 05 · Central orchestrator

Follow `app/api/ingestion_routes.py` → `app/database/event_queue.py` or the migration's `accept_input` → `app/workers/background_worker.py` → `app/workflows/orchestrator.py`. A dedicated reply consumer claims eligible rows alongside the FIFO worker. Row locks, attempt checks and a 15-minute lease prevent concurrent commits. The worker checks the task, tenant and recorded owner access. `event_routing.py` handles local feedback, catalog changes and metrics. Catalog changes flag affected stale drafts for review. Instagram refreshes compare cumulative snapshots without adding them together. Only the delivery worker can publish.

For generation, `creative_context.py` and `context_builder.py` combine fresh products, policy, relevant memory and session choices. Customer text remains separate from the trusted task. Each workflow selects its own tools in Python.

## 06 · Marketing and scheduling

1. Save the brand via `PUT /brand`. Supply current catalog data through `POST /products`. For example, `{"name":"House blend","details":"250 g bag","price":420,"currency":"INR","stock":28}`. Include an optional image `asset_id` and timezone-aware `valid_until`. Read `GET /products` and use its `updated_at` as a URL-encoded query parameter on `PUT /products/{id}` or `DELETE /products/{id}`. PUT replaces the product. Product changes invalidate pending approvals for the business. The catalog requires an owner or an authorized integration to supply updates.
2. Send a campaign to `POST /jobs`. Replace the example dates with future times. Add `product_ids` to constrain product context, and an optional standalone `session_id`. Without a selection the model sees up to 30 recently updated unexpired products. The earliest expiry among supplied facts and offers limits the plan.

```json
{
  "kind": "campaign",
  "brief": "Launch the house blend. Lead with origin, then brewing tips, then the weekend tasting.",
  "events": ["Saturday tasting at the shop"],
  "count": 3,
  "variants": 2,
  "recurrence": {"start": "2030-03-01T10:00:00+05:30", "every_days": 2, "occurrences": 6},
  "min_gap_hours": 36,
  "expires_at": "2030-03-14T18:00:00+05:30",
  "auto_generate": true,
  "lead_hours": 24
}
```

3. Poll `GET /jobs/{id}` until ready. Each variant requests one complete plan. Inspect `result.candidates[position]` for alternatives and score components. Ranking uses brief overlap, recurring public comment topics, copy diversity and observed engagement by style. These are heuristics. Timing uses OR-Tools, verified activity by UTC hour and the owner score. Rebalancing still requires an explicit request. A learning update never moves an approved slot. Instead of recurrence, provide explicit `slots` such as `[{"at":"2030-03-01T12:00:00Z","score":85}]`. Recurrence generates a finite pool of times at a fixed UTC offset. Supply explicit times for daylight-saving transitions.
4. Read the current schedule from `GET /campaigns/{id}/slots`. The job's suggested times preserve the original proposal. Send `PUT /slots/{id}` with the last `updated_at` and any of `scheduled_at`, `locked`, `paused` or `choice`. Unlock before moving. Select a candidate before drafting. Pausing or moving an approved slot revokes approval. A move updates the linked draft. Use `POST /campaigns/{id}/rebalance` after new outcomes arrive to recalculate free slots in the original time pool. Inspect the returned job for changes. Locked, paused, elapsed and already drafted entries stay fixed.
5. Use `POST /jobs/{id}/posts/{position}` to create a draft immediately. For unscheduled campaigns append `?choice=1` to select an alternative. Automatic drafting uses the existing worker's one-minute check. Manual and automatic paths share one request key per position. The worker prepares Studio drafts for images and videos and validated copy for text. A scheduled carousel renders every slide with the chosen JPEG or a newly generated background. Set `replenish=true` with `auto_generate=true` and a recurring schedule containing exactly `count` occurrences to renew a batch at the same fixed interval. The next campaign receives its own ID and slots. `POST /campaigns/{campaign_id}/stop` stops future renewals along the chain and retains existing batches. Pausing a slot holds completion.
6. Optional `POST /jobs/{post_id}/render?asset_id={jpeg_id}` queues private poster, carousel or video rendering. Read the render job's `result.asset_id` or ordered `asset_ids`. Posters and carousels use Playwright and need a JPEG background. Use the query parameter `orientation=portrait`, `landscape` or `square`. Reels default to portrait, videos to landscape, posters to square. Studio scenes accept a private JPEG or MP4 `asset_id` alongside `title` and `seconds`. Clip sound is muted. Piper narration generates timed subtitles from measured speech segments. Ordinary posters use a headline and background. Studio image renders use the saved headline, detail, CTA, logo, palette, alignment and normalized positions. They default to portrait and also accept landscape. Review the actual file because browser fonts and layout can differ. Rendering does not attach or publish the result. Pass the final asset IDs to the media review endpoint in block 09. Instagram can publish one image, one reel or the reviewed image carousel.

## 07 · Customer engagement

Attachment DMs go to a human without retaining attachment URLs or sending attachments to a model. The classifier can mark a concrete purchase or booking request as qualified. Owners can correct lead status in the inbox.

- Signed `POST /webhooks/instagram` events retain the original comment target, parent thread and media ID when supplied. DMs group by account and sender. Original captions come from sent posts or an authorized Graph lookup when available. Local classification precedes cloud writing. The model receives up to 20 recent thread entries. Only sent business replies enter the conversation history.
- `GET /inbox?state=human&urgent=true` and `GET /inbox?lead=new` return matching threads. Use `GET /inbox/{thread_id}?offset=0` for messages, classifications, validated reply options and available post context. Both lists support offsets of 50.
- `PUT /inbox/{thread_id}` accepts the last `updated_at` and a `state` of `open`, `human` or `resolved`, and/or a `lead` stage of `none`, `new`, `qualified`, `won` or `lost`. Taking over revokes automated approvals. Reopening allows future AI suggestions.
- `POST /inbox/{thread_id}/messages/{job_id}/respond` takes either `{"option":1}` or `{"text":"Which pickup time works for you?"}`. Options require an open thread. A human response goes through validation in a new job version. Poll that job, then explicitly approve it via `POST /jobs/{id}/approve`. Instagram delivery still requires the configured account, worker delivery flag and a valid DM window. A creative vote never sends a reply.

## 08 · Session context and feedback

Create a standalone session with `POST /sessions` and `{"title":"Launch direction"}`. Pass its ID to `POST /jobs` or `POST /studio/edit`. Alternatively include a `campaign_id` or `thread_id` at creation to automatically apply direction to that campaign's drafts or customer conversation. Use `GET /sessions` and `GET /sessions/{id}` for discovery, history, active direction and locked rules. Page older revisions with `?before=26`.

Append to `POST /sessions/{id}/feedback` using the current revision, starting at zero. A stale revision returns HTTP 409. The response contains the new revision. Each event records the author. Example payloads for successive requests follow.

```json
{"revision":0,"action":"instruct","instruction":"Use a dark navy background for this launch."}
```
```json
{"revision":1,"action":"edit","instruction":"Keep the shorter title.","project":{"headline":"Brew at home"}}
```
```json
{"revision":2,"action":"lock","style":"claims","instruction":"Never promise a medical benefit."}
```

- Actions include `instruct`, `edit`, `references`, `choose`, `reject`, `regenerate` and `approve`. These record creative feedback. Call the job or Studio endpoint separately to generate or authorize work. Use `refs` for up to eight asset UUIDs, `[]` to clear, and `expires_at` for temporary direction. The latest 20 active edits are used from a bounded history. Optional `project` stores up to 256 KB of JSON per revision for client restoration. Put desired model changes in `instruction`.
- A style vote needs a `job_id` and `style` to contribute to inferred preferences. Only the newest vote per independent job root and topic counts. Block 15 checks confidence and recency before the preference becomes reusable. Customer-thread feedback cannot train business-wide preferences.
- Studio saves, generations and approvals with a linked session now append feedback in the job transaction. Read the latest session revision before adding another command. An ordinary edit never counts as an endorsement.
- For a campaign session, new named preferences and locks apply within that campaign. Global rules remain active. Older business-wide preferences are preserved. Outside a campaign, `remember` and `forget` control named business preferences. `lock` and `unlock` control mandatory named instructions and invalidate prior approvals. Use `style` as the name. Business-wide commands and arbitrary project snapshots are disallowed in thread sessions.

## 09 · Validation and approval

All outbound work passes through `app/workflows/content_validation.py`. A draft carries a risk level. Its status still determines which actions are available.

| Risk | Handling |
| --- | --- |
| `blocked` | Correct the validation failure or supply the missing information. |
| `low` | Exact, independently validated owner FAQ response. Review is the default. |
| `standard` | Owner approves the specific post or reply version. |
| `human` | Complaints, urgent issues and sensitive cases go to human takeover. Owner-written replies still require validation and approval. |

For a text post or reply, `POST /jobs/{id}/approve` accepts `{"delivery":"manual"}` or `{"delivery":"instagram"}`. Include the current `updated_at` to reject a stale owner screen and an optional `scheduled_at` outside managed slots. Studio approval uses `POST /studio/edit` and the current render. A policy or profile change invalidates existing approvals. Use `POST /jobs/{id}/recheck` to validate unchanged completed copy again. Recheck returns to review and never sends. A draft marked `needs_fact` requires a verified correction or owner-written replacement through `/revise` first.

### Approving a final image, carousel or video

1. Save the draft. Studio uses `POST /studio/edit` with `action=save`. Use its current saved design, version index and `updated_at`. Existing approved media jobs returned to `blocked` by the migration need fresh review. For non-Studio jobs recheck the copy first.
2. Upload final files or render them. Call `POST /jobs/{job_id}/media-review` with the saved timestamp and ordered final asset UUIDs. Include `orientation` only for Studio. Use the same delivery and optional schedule in both steps. Calendar slots supply their own times. Replace example identifiers and timestamps.

```json
{
  "updated_at": "2030-03-01T12:00:00+00:00",
  "asset_ids": ["00000000-0000-4000-8000-000000000010"],
  "orientation": "portrait",
  "delivery": "manual"
}
```

3. The API checks JPEG or MP4 bytes, checks the orientation for Studio, and asks the configured Groq vision model to check the image or a contact sheet against the design, copy, policy and live catalog. Use `GROQ_VISION_MODEL` for an image-capable Groq model with JSON output. If unset, the API uses `GROQ_WRITING_MODEL`. Video needs FFmpeg and ffprobe on the API host. The response includes the caption, file hashes, signed preview URLs, `review_id` and `expires_at`. The owner must inspect the final files in order, including the whole video and all audio. Sampling cannot verify every frame or spoken claim. Approval explicitly attests to the uploaded output. It does not certify which renderer produced it.
4. Within 15 minutes send `review_id` and `confirmed_media=true` along with the approval request. For Studio use `POST /studio/edit` with `action=approve`, the saved `post_id`, current `parent`, identical `design`, `refs`, `updated_at`, reviewed `render` ID, `orientation` and the matching `instagram` flag. For other posts use `POST /jobs/{id}/approve`. A changed draft, file, owner, account, time, orientation or brand revision requires a new preview. Approval consumes the receipt atomically. Older clients that submit only a render ID must adopt this flow.
5. The worker verifies bytes before sending. Manual `GET /jobs/{id}/export` verifies the file hashes and returns all signed links in `files` plus the first link in `media` for compatibility. A carousel requires two to ten ordered JPEGs. Use matching aspect ratios for Instagram. When `result.slide_assets` is present, send those IDs in that order. Instagram prepares one container per slide and one parent. Only the parent reaches the final publish call and recovery lookup.

## 10 · Owner briefing, evidence and decisions

| Hook | Result |
| --- | --- |
| `GET /dashboard/briefing` | Rolling 24-hour briefing, previous-period comparison, counts per inbound topic, current review totals, urgent threads, open decisions and verified trends. |
| `GET /dashboard/evidence/{pattern_key}` | Trace a learning pattern's key to source jobs, original redacted feedback, external observations, decisions and linked measurements. Page source IDs with `offset` in steps of 50. |
| `GET /dashboard/review` | Current review drafts, escalations, blocked work, failures and uncertain deliveries. Use `GET /jobs/{id}` for the exact version. |
| `GET /dashboard/feedback` | Open, unexpired survey and review cases. Owners see all cases. Members see only their assignments. |
| `PUT /dashboard/feedback/{job_id}` | Supply the current `updated_at` and an `assignee` UUID or null as owner. An owner or the assigned member can send `updated_at` and `resolution` to close a case. |
| `POST /dashboard/questions` | Send `{"question":"Which requests recurred, and did our tasting lead to orders?"}`. Poll the returned insights job for analysis and sources. |
| `GET /decisions` and `GET /decisions/{id}` | Read decisions and their recent measurements. |

Complaints, sensitive cases, urgent feedback, requests for human help and unavailable classification appear in the owner queue and pending briefing counts. The original job holds the redacted evidence and assignment. Resolving a case changes its status to `ready`, removes it from pending counts and sends no customer message. Withdrawal and retention cleanup erase the resolution and assignment alongside the private input.

Members see only their assigned decisions via `GET /assignments`. They can mark their open items active or resolved using `PUT /decisions/{id}` with the current `updated_at`. Reassignment and cancellation require an owner. A campaign decision queues a three-post unscheduled plan atomically and returns `campaign_job_id`. Generated analysis contains `findings` with validated source keys into `citations`. The keys establish provenance. Owners should verify the model’s interpretation.

Create an action with `POST /decisions`. Optional `assignee` must be a member of the business. Attach `job_id`, `pattern_key` or `due_at` when useful. The action may be `investigate`, `task`, `experiment`, `resolve` or `campaign`.

```json
{
  "action": "experiment",
  "title": "Offer a tasting on Saturday",
  "goal": "Measure orders linked to the tasting",
  "learning_topic": "weekend tasting"
}
```

Update via `PUT /decisions/{id}` with the returned `updated_at`, a status of `open`, `active`, `resolved` or `cancelled`, and optionally a new assignee. Resolving requires `resolution`. Record measurements using the decision ID in block 14. A resolved decision with a learning topic can contribute one independent observation when linked results support a direction.

## 11 · Rejection and revision

- `POST /jobs/{id}/reject` stops the version and records `feedback`, optional `preserve` and an `issue` of `fact`, `tone`, `style`, `visual`, `quality` or `other`. A linked post session immediately receives the rejection.
- `POST /jobs/{id}/revise` accepts the same fields plus an optional `asset_id` for a post or `manual_text`. The worker compares the earlier version with the correction, identifies what to preserve, and uses the original post or reply generator. Only failed generated children count toward the three-failure limit. Validation failures and an explicit owner rejection of that child count once. Provider retries, successful revisions and manual edits do not increment the count. After three failures the owner supplies a manual correction. The counter starts at zero for legacy jobs because the old attempt number included successes.
- For a Studio image or reel, `issue=visual` regenerates the artwork in a new editable version while preserving caption, scene list, positions and logo. Render and review the new output before approval. For one slide or scene, pass zero-based `slide_index` or `scene_index`. With `manual_text` the target text is replaced directly. A scene retains its duration. Carousel revisions reuse known unchanged slides and return `result.slide_assets` when a JPEG background is available. A copy-only concept still needs a background for rendering.
- For a missing brand fact, include `fact_name`, `fact_value` and the current `profile_revision` from `GET /policy`. Saving the correction and queuing the new version are one transaction. The worker reads the fact back from the profile. For catalog corrections use `product_correction` instead of the general fact fields. Read the product timestamp from `GET /products`. Price and currency travel together. Stock and a future `valid_until` are also supported. The transaction verifies the draft, profile and product before committing. A conflict returns 409 and rolls back the entire correction. The worker reads the live row by ID. Replace the example values before submitting.

```json
{
  "issue": "fact",
  "feedback": "Use the corrected price and verify stock.",
  "profile_revision": "00000000-0000-4000-8000-000000000020",
  "product_correction": {
    "product_id": "00000000-0000-4000-8000-000000000021",
    "updated_at": "2030-03-01T12:00:00+00:00",
    "price": 350,
    "currency": "INR",
    "stock": 5
  }
}
```

- `GET /jobs/{id}/history` returns the version family and delivery audit trail. An approval binds the payload to an action ID. Editing requires a new authorization.

## 12 · Owner policy

Read `GET /policy` before each update. `PUT /policy` replaces the policy using its current version. Include all rules you want to retain. A concurrent edit returns HTTP 409. Creative session locks and the original brand rules remain independently active. Use `GET /policy/versions` to inspect history and `POST /policy/restore` with `{"version":3,"from_version":1}` to create a fresh revision. Restoring a policy turns automatic replies off.

```json
{
  "version": 0,
  "policy": {
    "rules": {
      "all": {"banned_phrases": ["guaranteed results"]},
      "reply": {"locks": {"voice": "Use plain language and no sarcasm."}}
    },
    "auto_replies": false,
    "daily_limit": 5,
    "faq": [{"question":"When are you open?", "fact_key":"hours", "answer":"8 am to 6 pm"}]
  }
}
```

FAQ answers must exactly match existing brand facts. Optional `paused`, `formats` and `accent` control publishing, allowed post formats and a Studio hex accent. Scopes are `all`, `post`, `campaign`, `design` and `reply`.

Leave `ENABLE_AUTO_REPLIES=false` for the hackathon. Automatic permission requires a first-version exact FAQ match, a low-risk classification, a valid answer, an open thread, current owner permission, a connected account, the rolling 24-hour quota, business opt-in and both `ENABLE_DELIVERY` and `ENABLE_AUTO_REPLIES` on the worker. This never authorizes generated free-form text.

## 13 · Delivery and recovery

The existing Supabase queue and Python delivery worker prioritize replies. A new authorization gets an immutable digest of the approved input, output, version, business, account, recipient, approver and time. The database allows one final dispatch per claimed attempt. The worker rechecks current permissions, facts, policy and schedule just before dispatch.

- Temporary preparation failures before dispatch can retry. Ambiguous results after dispatch require reconciliation. Rate limits use exponential backoff, with at most three delivery attempts. Confirmed failures can use `POST /jobs/{id}/retry` for fresh review. Use `GET /jobs/{id}/export` for an approved manual export or verified fallback after a confirmed failure.
- A timeout after dispatch becomes `uncertain`. The worker checks the original post container up to five times. `POST /jobs/{id}/reconcile` requests a read-only lookup. Only explicit publication success or terminal failure resolves the container automatically. See [Meta's Instagram platform collection](https://github.com/fbsamples/messenger-platform-samples/blob/main/postman/instagram-platform-api.postman_collection.json) for the container states.
- A reply timeout or ambiguous result requires checking Instagram. After checking, use `POST /jobs/{id}/confirm-delivery` with the exact `approval_id`, `outcome` of `sent` or `failed` and a short `evidence` note. Include `external_id` for sent actions and optional `sent_at`. If a container confirmed publication without returning the media ID, attach the actual media ID here before metrics sync. Confirmation never publishes. Never report a failure based only on a missing response.

## 14 · Customer and business outcomes

`POST /outcomes` accepts one measurement per stable source UUID. Supply a real observation time and replace example identifiers. Use opaque customer IDs consistently across purchases, without contact information. A linked job must have been sent before the outcome. A decision must already exist.

```json
{
  "source_id": "8d92f41a-09f6-46c7-82a0-fbd870ddc1ce",
  "customer_id": "efc6fd5b-e362-4821-b44c-2f9584135ca5",
  "decision_id": "6ffa5551-ca1b-44c8-b294-2a4c37794c14",
  "source": "store",
  "metric": "orders",
  "value": 1,
  "observed_at": "2027-01-01T10:30:00Z",
  "follow_up": true
}
```

Use `source` of `owner`, `store`, `crm`, `survey`, `support` or `experiment`. Optional `window_start` records when the sample starts. Supply a three-letter `currency` for revenue. Satisfaction uses 1–5. Counts are whole numbers. Setting `follow_up` queues an owner insights job in the same transaction. Reusing the same source ID with different values returns HTTP 409.

`GET /outcomes` accepts optional `job_id` and `decision_id` filters. Both this route and the briefing accept timezone-aware `start` and `end` parameters for a half-open interval of up to 366 days. Totals use the observation timestamp. The report separates enquiries from orders, groups revenue by currency, counts repeat purchasers by customer ID and compares the preceding equal-length window. Use `POST /jobs/{job_id}/metrics` for a manual refresh. Set `SYNC_INSTAGRAM_METRICS=true` on one worker to refresh posts sent within the last 30 days every six hours. Available measurements include likes, comments, views, reach, saves and shares. Unavailable fields are omitted. The latest per-post row still feeds lifetime analysis. The append-only sample table powers the briefing and period totals. `instagram_change` sums signed changes, `instagram_lifetime` sums the last known reading per post at each period boundary, and `missing_baselines` counts initial readings without a predecessor. A first reading of 100 then 110 yields a measured change of 10. Earlier overwritten snapshots cannot be recovered. Changes are attributed to the reading time. The events list still shows the latest outcome records. External purchases, surveys and service records still need an integration or owner submission.

## 15 · Continuous learning and evidence checks

The existing Python worker checks for dirty businesses every minute. Profile changes, new decisions, job status transitions, external observations and metric updates schedule a pass. The worker also revisits each business every six hours to age evidence. Concurrent changes invalidate the in-flight result. The API and worker share one evaluator and one atomic database update.

| Stream | Automatic inputs | Integration inputs |
| --- | --- | --- |
| Owner | Style-tagged edits, selections, rejections and approvals grouped by draft family | Owner choices made outside Studio |
| Customer | New classified questions, purchase enquiries and complaints grouped by topic | Reviews, surveys and product requests |
| Community | Language and explicit positive or tired reactions to business humour | Reactions from other channels |
| Content | Published posts grouped by format and reach availability, with engagement by style and UTC hour | Comparable experiment results |
| Business | Orders, revenue, resolutions and complaints linked to sent jobs | Attributed decisions, experiments or sales |

A business needs a saved profile. Existing posts and feedback within the time window are evaluated after migration. Older inbound messages without the new tenant-specific sender key cannot establish independent customer evidence. The learner uses classification labels and pseudonymous equality keys. It does not copy conversation bodies into memory.

### Owner hooks

- `GET /learning` returns the latest evaluation time, next run and report. Each pattern includes stream, scope, topic, confidence, state, evidence source IDs and expiry. Discard reasons are counted separately. A source ID identifies a job, feedback row or external event.
- `POST /learning/refresh` runs a pass immediately. A concurrent change returns HTTP 409. The worker will also retry on its next pass.
- `POST /learning/evidence` records a structured external observation. Reuse the same source UUID for a retry and the same subject UUID for repeated observations about one customer, experiment or post. Use an opaque subject ID. Send a short topic without private text. `GET /learning/evidence?offset=0` lists external observations, and `DELETE /learning/evidence/{id}` retracts a row by its returned record ID. Recalculation happens on the next pass.

```json
{
  "source_id": "91555ba1-80b0-4ea0-9db7-73d824a43165",
  "subject_id": "0ec44916-104c-4b09-977c-853f4773bb27",
  "stream": "business",
  "topic": "weekend tasting",
  "positive": true,
  "attributed": true,
  "observed_at": "2027-01-01T08:00:00Z",
  "scope": "campaign"
}
```

Replace the timestamp with the actual observation time. Business evidence requires attribution to a sent job or an explicit external attribution flag. The caller is responsible for external attribution and stable identities. The system does not connect to a shop or CRM by itself.

### Evidence rules

Local classification can supply a short generic need label. TF-IDF identifies repeated two-word phrases across at least three independent participants. The same evidence checks apply before these phrases enter memory. This is lexical grouping and can miss synonyms. Formal policy locks and campaign preferences suppress matching inferences.

1. Use the last 90 days. Reject future dates, unsafe labels, spam, unlinked outcomes and coordinated copies of the same normalized message within 24 hours. Count the latest vote per independent subject within each stream, topic, task and campaign.
2. Compare at least five published posts of the same format and reach availability. Normalize by reach when supplied. Ignore ties at the median and extreme high outliers using the median and median absolute deviation.
3. Start with a Beta(1,1) prior. Halve each vote's weight every 30 days. Require three independent subjects and a posterior mean of at least 0.75 in one direction. Both positive examples and negative counterexamples can qualify. These are heuristics set in code and do not prove causation.
4. Keep `hypothesis`, `conflict` and `owner_override` out of generation. Only `verified` patterns become learned memory. Owner locks, explicit named preferences, direct memory on the same topic and deletion records take priority. Weakening evidence retires the learned record. Repeated evaluations with unchanged evidence do not create new versions.

## 16 · Evolving multimodal memory

Read `GET /memory` for active records, or use `?include_retired=true` for expired and retired records. Each item belongs to a business and one category of `brand`, `audience`, `community`, `performance` or `decision`. Scope can be `all`, `post`, `reply`, `campaign`, `design` or `insights`. An optional `campaign_id` further restricts use to a particular campaign. Owner notes are active immediately. Use the session lock command for mandatory rules.

- `POST /memory` creates an owner note. Include an optional JPEG `asset_id`, `topic`, `campaign_id`, `expires_at` or `counterexample`. Use the same normalized topic as a learned item to override it.
- `PUT /memory/{id}?revision=2` replaces the fields with an owner-controlled revision. Editing learned guidance protects it from future automatic replacement.
- `GET /memory/{id}/versions` returns the history in descending revision order. `POST /memory/{id}/restore` with `{"revision":4,"from_revision":2}` copies an earlier unexpired version into a new owner revision.
- `DELETE /memory/{id}?revision=4` clears memory content, embedding, linked reference and snapshots. The record keeps an opaque key to block relearning that inferred pattern. Deleting memory leaves the original asset, source observations and existing Studio job records intact.
- `POST /memory/search` accepts `{"task":"design","prompt":"Dark green packaging","limit":6}` plus optional campaign and reference asset UUIDs. Results include revision, source, relevance score and counterexample flag. The caller's reference appears separately from learned examples.

Example owner note for `POST /memory` follows. Add a JPEG ID from `GET /assets` to pair it with a visual example.

```json
{
  "category": "brand",
  "scope": "design",
  "topic": "packaging",
  "content": "Use the forest green sleeve for the house blend.",
  "counterexample": false
}
```

With `ENABLE_RETRIEVAL=true`, the worker indexes text with EmbeddingGemma and JPEGs with SigLIP. Postgres compares each vector only within its own modality. Scoped text search works without the embedding service. The ranker combines similarity, recency, confidence and task relevance. Studio can pass up to two positive recalled image examples to artwork generation, subject to the existing image input limit. Counterexamples inform text reasoning and are excluded from recalled artwork inputs. Expired records stop appearing in retrieval immediately. The hourly retention pass archives expired memories and removes old external observations.

New image and video assets queue indexing when retrieval is enabled. Use `POST /memory/reindex?offset=0` to backfill up to 50 assets and active memories per request. Continue with the returned `next_offset` until null. Owner-only `POST /memory/assets` takes the same search body as memory search. It finds private media by label, selected caption, visual reference and optional speech embedding. Automatic design retrieval considers selected examples. Deselecting an example removes it from that path. Video visuals use a sampled contact sheet.

Setting `GROQ_TRANSCRIPTION_MODEL` opts into sending up to 120 seconds of extracted speech per clip to the configured Groq transcription service during video review or indexing. The index stores a vector and discards the temporary audio and transcript. Leave it empty to disable. Owner review of the entire video remains required.

Read the code in execution order from `app/workers/learning_worker.py` through `app/intelligence/continuous_learning.py`, `evidence_checks.py`, the migration's `save_learning` function, `memory_management.py` and `knowledge_retrieval.py`. The API entry points are `app/api/learning_routes.py` and `app/api/memory_routes.py`.

## 17 · Evaluation, monitoring and governance

- `GET /monitoring?days=30` reports run time, queue delay, failures, approved posts, resolved cases and quality for a 1–365 day window. Current storage, outstanding sends, overdue approved posts, retired patterns, retention backlog and active controls describe the current business. Repeated platform IDs need investigation to confirm duplicate sends. For delivery history use block 13.
- `GET /monitoring/runs` accepts `job_id`, `task` and `offset`. Runs link worker attempts, Studio generations and approvals, learning passes and dispatch results to their workflow and control versions. Recorded calls include model IDs, available token counts and system instruction hashes. Traces exclude the brief, reply and credentials. API logs include the route template, business ID, duration and response status. Investigate unauthorized requests in server logs and suspicious input in the intake receipts.
- `POST /monitoring/reviews` accepts one assessment per run. Send `run_id` and any applicable fields from `brand_fit`, `facts_correct`, `reply_correct`, `expected_intent` and `should_escalate`. All supplied checks must pass. The server compares owner labels with the original intent and escalation state. Escalation recall counts caught cases among examples that needed escalation. Missing assessments remain unknown. Read `GET /monitoring/reviews` for the evaluation history.
- `GET /monitoring/controls/{task}` returns the current revision and history. A new workflow starts at revision 0 with no limits. Supported tasks are `brand`, `directions`, `campaign`, `post`, `reply`, `insights`, `image`, `video`, `index`, `rebalance`, `catalog_change`, `performance`, `review_feedback`, `studio`, `validation` (manual rechecks), `delivery` and `learning`.

For example, send this to `PUT /monitoring/controls/{task}` with `task` set to `reply` after checking the current revision. The example thresholds are optional.

```json
{
  "revision": 0,
  "paused": false,
  "reason": "Check the first ten owner-rated replies",
  "limits": {
    "max_failures": 3,
    "max_tokens": 100000,
    "min_reviews": 10,
    "min_pass_rate": 0.9,
    "stop_on_missed_escalation": true
  }
}
```

Limits are evaluated after each run or assessment over the last 24 hours since the latest control change. A breach appends a paused revision for that business and task. Read `GET /monitoring/alerts` or poll `GET /events` for `workflow_controls` changes. Automatic pauses also enter the incident feed. An in-progress inference can finish. Paused generation jobs that were already queued move to failed and can be retried explicitly. Paused deliveries wait for resume and recheck permissions.

To resume after investigation, send the current revision, `paused` set to false and a reason. Omit `limits` to retain them, supply a complete replacement, or use `restore_revision` to copy earlier limits into a new revision. This restores controls only. Application code and model changes use the normal deployment process.

Costs are estimates from recorded tokens and generated images. Set both `inr_per_million_tokens` and `inr_per_image` before setting `max_inr`. Set zero only for known free usage. Unpriced usage makes the total and unit costs unknown. Unit costs divide the business-wide estimated spend by approved posts or resolved cases. Storage and hosting bills are excluded. Pre-migration files can have unknown size.

### Release checks and incidents

Use `GET /monitoring/history/{area}` with `quality` for reviewed samples per workflow, model, prompt and controls revision, `drift` for verified additions, retirements, reversals and confidence movement, `access` for selected authenticated reads, writes and denied routes, or `incidents` for escalations, failures, uncertain deliveries and automatic pauses. Access records exclude request bodies. They cover FastAPI, not direct Supabase calls. Audit and incident rows expire after 90 days and learning change counts after 180 days.

An optional HTTPS operator receiver uses worker-only `WORKFLOW_ALERT_URL` and `WORKFLOW_ALERT_TOKEN`. It receives business, event and resource IDs, event type and creation time. Deduplicate by event ID. Delivery uses a bearer token and up to five attempts. Leave these settings empty to keep alerts internal.

Use `uv run --extra analytics python check_release.py` for an offline test run with code and classifier prompt fingerprints. Add `--local-classifier` to evaluate synthetic multilingual, purchase, sarcasm and escalation cases with the configured Ollama instance. Review failures before deploying. Rerun after changing models or prompts. The script never publishes.

Run `uv run --extra analytics pytest tests` from the backend for regression checks. The intake and monitoring tests use isolated provider responses and never send Instagram messages.

## Future integration hooks

Poll `GET /events?after=0&limit=100`. Handle each event once by ID and save `next_cursor` after processing the batch. Policy versions, decisions, outcome records, learning evidence, completed evaluations and memory changes also emit events. Look up a measurement event with `GET /outcomes/{outcome_id}` and use the resource ID from the event. Events include resource, resource ID, operation, status if applicable and timestamp. They contain no message bodies. Fetch the current resource via the owner endpoints. Multiple clients can maintain separate cursors. The feed is pull-based and requires no public callback URL.

Use a fresh UUID in `Idempotency-Key` for new job, render and rebalance submissions. Reuse it only on retries. HTTP 409 means the version or lifecycle changed. Reload before retrying. The service role stays on the backend. Applying this migration does not activate publishing.
