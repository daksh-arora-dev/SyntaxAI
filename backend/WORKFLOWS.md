# Campaign, inbox and creative session APIs

Apply [20270101165000_campaigns_inbox_and_creative_sessions.sql](supabase/migrations/20270101165000_campaigns_inbox_and_creative_sessions.sql) after the four earlier migrations. Run FastAPI and the existing worker with the same database. Use `uv run --extra analytics python -m app.worker` for planning, with the media and local extras from [backend setup](README.md) when needed. No new API keys are required.

All paths below use `/businesses/{business_id}` and a Supabase owner bearer token. The Instagram webhook retains its own signature verification. Request and response examples use zero-based indexes. Use the deployed API's `/docs` for interactive requests.

```mermaid
flowchart TD
    A[06 Owner brief + products + events] --> B[Plan variants and score concepts]
    B --> C[Optimize candidate times]
    C --> D{Calendar slot}
    D -->|Paused| E[Wait for owner]
    E --> D
    D -->|Lead time or owner request| F[Prepare post or artwork]
    G[07 Signed Instagram webhook] --> H[Deduplicate and link thread]
    H --> I{Local classification}
    I -->|Spam| J[Quarantine]
    I -->|Sensitive, urgent or unavailable| K[Owner takeover]
    I -->|Enquiry or conversation| L[Context and reply options]
    I -->|Buying or booking| M[Flag lead]
    M --> L
    K --> N[Owner reply]
    O[08 Session feedback and references] --> P[Scoped direction]
    O -->|Explicit lock| Q[Mandatory rule and new brand revision]
    O -->|Repeated independent choices| R[Optional preference]
    R --> P
    P --> B
    P --> F
    P --> L
    Q --> S[Validate exact content]
    F --> S
    L --> S
    N --> S
    S -->|Blocked| T[Owner revision]
    T --> O
    S -->|Passed| U[Owner review and approval]
    U --> V[Recheck profile, expiry, slot and handoff]
    V --> W[Manual export or enabled Instagram delivery]
    W --> X[Outcomes and metrics]
    X -->|Next plan or rebalance| C
```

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

3. Poll `GET /jobs/{id}` until ready. Each variant requests one complete plan. Inspect `result.candidates[position]` for alternatives and score components. Ranking uses brief overlap, recurring public comment topics, copy diversity and observed engagement by style. These are heuristics. Timing uses OR-Tools, activity by UTC hour and the owner score. Instead of recurrence, provide explicit `slots` such as `[{"at":"2030-03-01T12:00:00Z","score":85}]`. Recurrence generates a finite pool of times at a fixed UTC offset. Supply explicit times for daylight-saving transitions.
4. Read the current schedule from `GET /campaigns/{id}/slots`. The job's suggested times preserve the original proposal. Send `PUT /slots/{id}` with the last `updated_at` and any of `scheduled_at`, `locked`, `paused` or `choice`. Unlock before moving. Select a candidate before drafting. Pausing or moving an approved slot revokes approval. A move updates the linked draft. Use `POST /campaigns/{id}/rebalance` after new outcomes arrive to recalculate free slots in the original time pool. Inspect the returned job for changes. Locked, paused, elapsed and already drafted entries stay fixed.
5. Use `POST /jobs/{id}/posts/{position}` to create a draft immediately. For unscheduled campaigns append `?choice=1` to select an alternative. Automatic drafting uses the existing worker's one-minute check. Manual and automatic paths share one request key per position. The worker prepares a Studio draft for images and videos, or validated copy for text and carousel concepts.
6. Optional `POST /jobs/{post_id}/render?asset_id={jpeg_id}` queues private poster, carousel or video rendering. Read the render job's `result.asset_id` or ordered `asset_ids`. Posters and carousels use Playwright and need a JPEG background. Video uses a vertical Remotion composition with timed scene text, an optional JPEG and Piper narration when supplied. Rendering does not attach or publish the result. Use the Studio approval flow or attach a single asset through `POST /jobs/{post_id}/revise`. The existing Instagram publisher accepts one image or reel. Multi-image delivery remains separate.

## 07 · Customer engagement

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
- A style vote needs a `job_id` and `style` to contribute to inferred preferences. Only the newest vote per independent job root counts. Three roots and a Beta posterior mean of at least 0.75 are required. Customer-thread feedback cannot train business-wide preferences.
- `remember` and `forget` control named business preferences. `lock` and `unlock` control mandatory named instructions and invalidate prior approvals. Use `style` as the name. Business-wide commands and arbitrary project snapshots are disallowed in thread sessions.

## Future integration hooks

Poll `GET /events?after=0&limit=100`. Handle each event once by ID and save `next_cursor` after processing the batch. Events include resource, resource ID, operation, status if applicable and timestamp. They contain no message bodies. Fetch the current resource via the owner endpoints. Multiple clients can maintain separate cursors. The feed is pull-based and requires no public callback URL.

Use a fresh UUID in `Idempotency-Key` for new job, render and rebalance submissions. Reuse it only on retries. HTTP 409 means the version or lifecycle changed. Reload before retrying. The service role stays on the backend. Applying this migration does not activate publishing.
