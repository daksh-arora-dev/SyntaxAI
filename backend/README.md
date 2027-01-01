# AI Marketing Manager backend

FastAPI handles signed-in requests and Instagram webhooks. A Python worker processes Supabase Queues jobs and checks the calendar for due work. Run the API on Render and the worker on your laptop. Both must use the same Supabase project.

See the [workflow chart and hooks for blocks 01–17](WORKFLOWS.md) for onboarding, signed ingestion, scheduling, conversations, delivery, learning and monitoring.

## Business access

Apply each missing [migration](supabase/migrations/) once in filename order in the Supabase SQL editor. The marketing migration requires the vector extension in the extensions schema, the marketing_events queue, and the existing business membership tables. If you already ran the business migration, skip it.

Keep `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` and `FRONTEND_ORIGINS` on Render. Add `SUPABASE_SECRET_KEY` for the server-only marketing tables, private bucket and queue functions. Use the server secret only in FastAPI and the worker. The browser uses the publishable key. See [frontend setup](../README.md#connect-supabase).

`GET /businesses` lists the current user's memberships. `POST /businesses` takes `{"name":"Coffee House"}` and creates the owner membership in the same transaction. The API verifies the user's access token and checks membership through row-level security before accessing business data. Members can read the brand and assets. Owners control jobs, memory, outcomes and delivery.

## Deployment order

Stop the old worker and apply only missing migrations, in filename order. After the Phase 1 review migration, apply the following files.

1. [20270102100000_delivery_and_measurements.sql](supabase/migrations/20270102100000_delivery_and_measurements.sql)
2. [20270102110000_inbox_campaigns_and_studio.sql](supabase/migrations/20270102110000_inbox_campaigns_and_studio.sql)
3. [20270102120000_media_search_and_governance.sql](supabase/migrations/20270102120000_media_search_and_governance.sql)

Deploy the matching API and worker together. Leave publishing, automatic replies, managed credentials, audio transcription, metrics polling and external notifications off until explicitly configured. The current frontend will need the media review integration before it can approve rendered posts.

For optional features see [the workflow guide](WORKFLOWS.md). Managed connections use Supabase Vault and an existing Instagram Login token. Set `MANAGED_INSTAGRAM=true` on both services and `SYNC_INSTAGRAM_METRICS=true` on one worker for automatic measurements. Audio transcription sends audio to Groq only when `GROQ_TRANSCRIPTION_MODEL` is configured. Use the media extras and a Chromium installation for scheduled carousels. Run the release checks with `uv run --extra analytics python check_release.py`.

## Phase 1 upgrade

Stop delivery workers, apply [the review migration](supabase/migrations/20270102090000_review_integrity_and_revisions.sql) after the monitoring migration, then complete the deployment order above. Pending media approvals return to review as blocked drafts. The new media approval API requires a saved version, a 15-minute review receipt and explicit confirmation. [See blocks 09–11](WORKFLOWS.md#09--validation-and-approval) for payloads, case handling and product corrections. Text-only approvals keep their existing API.

## Creative Studio

Open **Creative studio** for a new post, or choose **Review** on a post in Calendar, Reviews or Campaigns. Both paths use the same editor. Owners can save drafts before adding a brand profile. Generation and approval use the current profile.

- Set `GROQ_API_KEY` on **both** the API and worker. Set `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` on both for artwork. Never put these secrets in the Next.js environment.
- The API streams Studio edits directly. For scheduled drafts, enable publishing times and automatic generation in the campaign form. The running worker checks every minute and queues one draft per planned post when its lead time starts. Approval is separate. Studio Instagram scheduling requires `ENABLE_DELIVERY=true` and Meta credentials on both services.
- Studio uses the existing marketing tables and private media bucket. Each post stores its version tree, references, and recorded model requests in `marketing_jobs.result`. Saved prompts can include business details and reference text. Treat Context copies and project ZIPs as private. Earlier jobs without request records cannot show historical prompts.
- Reference images guide Cloudflare. Chat receives media metadata plus up to 8,000 characters from each UTF-8 text file or the first ten pages of a text PDF. MP4 sources are used as backgrounds. The editor encodes silent motion compositions with browser H.264 support. The separate narrated reel tool still uses the worker.
- In the editor, drag dividers to resize, double-click to reset, or use the arrow keys with a divider focused. The top bar toggles panels. Save a revision before switching branches. PSD downloads contain separate raster layers. The ZIP includes both layouts, assets, caption and project data.

Studio routes live in `app/api/studio_routes.py`, model calls in `app/workflows/design_generation.py`, and automatic drafting in `app/workers/generation_scheduler.py`. Run `uv run pytest tests/test_studio.py` to exercise the workflow without live services.

## Start the worker

Use [the environment template](.env.example) for `backend/.env`. For writing and planning, set `SUPABASE_URL`, `SUPABASE_SECRET_KEY` and `GROQ_API_KEY`. The model IDs are configurable. From `backend/` run:

```powershell
uv run --extra analytics python -m app.worker
```

For a local API, set the publishable key too. Run `pnpm dev:api` at the repository root in another terminal. Open [Swagger](http://127.0.0.1:8000/docs) and use **Authorize** with a Supabase access token. Hosted API docs use the same `/docs` path. The Dockerfile runs the API. A worker must be running to process queued jobs.

| Feature | Additional setup |
| --- | --- |
| New business | Use `/onboarding` to select historical examples and generate moodboards, then save the approved brand. |
| Store, survey or CRM | Optional `SOURCE_CONNECTIONS` on the API. See the signing example in block 02. |
| Monitoring | Review `/monitoring` and set optional limits per task. Block 17 documents alerts, rates and resuming paused work. |
| Delivery checks | JPEGs use Pillow. MP4 review requires FFmpeg and ffprobe on the API host. The Dockerfile installs both. Use a vision-capable Groq writing model. The owner reviews audio and all video frames. |
| Automatic FAQ replies | Keep `ENABLE_AUTO_REPLIES=false` for the hackathon. Only an exact saved FAQ with owner opt-in can qualify. See block 12. |
| Customer classification | Start Ollama and pull `qwen3.5:2b`. Unavailable classification sends replies to owner review. |
| Vector retrieval | Set `ENABLE_RETRIEVAL=true` on API and worker. Pull `embeddinggemma:300m` in Ollama. Include `--extra local` in the worker command for SigLIP. New memories and images get indexing jobs. Both vector spaces use 768 dimensions. |
| Remote Ollama | Set `OLLAMA_URL` to the protected Cloudflare Tunnel and supply both Access credentials. Local workers default to loopback. |
| Cloud images | Set `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` on the API and worker. Fast uses FLUX.1 Schnell and quality uses FLUX.2 Klein. |
| Local fallback | Set `SD_CPP_BINARY` to the stable-diffusion.cpp CLI and `SD_MODEL_PATH` to SD 1.5 weights. |
| Posters | Run `uv run --extra media playwright install chromium` once. Include `--extra media` in the worker command. |
| Reels | Run `pnpm install` in the repository root. Install the Remotion browser on the worker. For narration set Piper binary and voice paths and supply FFmpeg. |

For all extras together use `uv run --extra analytics --extra media --extra local python -m app.worker`. To reuse an installed Chrome browser for both posters and reels, set `BROWSER_EXECUTABLE` to its full path and skip the browser downloads. The API communicates with Supabase and the worker calls Groq, Cloudflare, Ollama and Instagram through HTTP. Model weights and external binaries live outside this repository.

## Draft and review a post

All paths below are relative to `/businesses/{business_id}`. Pass `Authorization: Bearer <access_token>`.

1. Save the full brand with `PUT /brand`. Each save changes its revision. Existing drafts require revalidation after a change. To get an initial suggestion, first submit a `brand` job with a brief and optional image ID. Review the suggestion before saving it.

```json
{
  "description": "Independent coffee shop",
  "audience": "Students",
  "voice": "Warm, brief and direct",
  "facts": {"hours": "8 am to 6 pm", "espresso": "₹80"},
  "rules": ["Write in English"],
  "banned_phrases": ["guaranteed results"]
}
```

2. Upload an optional raw JPEG or PNG body, up to 10 MB, using `POST /assets?label=Storefront`. Use `GET /assets` for IDs and `GET /assets/{id}` for a temporary link. Include `asset_id` in a post to attach media.
3. Submit `POST /jobs` with `{"kind":"post","brief":"Introduce the espresso","style":"casual"}`. Send a UUID in `Idempotency-Key` and reuse it for retries of the same request.
4. Poll `GET /jobs/{id}`. A post or reply reaching `review` has passed text checks. Inspect its exact text and media. Use `POST /jobs/{id}/revise` with `{"feedback":"Make it shorter"}` to create a new version. Include `manual_text` for an owner edit, or `asset_id` for a new attachment. An escalation or three failed generated revisions requires owner text.
5. For manual text-only posts and replies send `{}` to `POST /jobs/{id}/approve`. For final media, [preview and confirm the files](WORKFLOWS.md#approving-a-final-image-carousel-or-video) first. Use `GROQ_VISION_MODEL` when the writing model cannot process images. Retrieve the approved text and optional media link with `GET /jobs/{id}/export`. For scheduling, supply a timezone-aware ISO timestamp in `scheduled_at`. The calendar accepts `GET /calendar?start=2027-01-01T00:00:00Z&end=2027-02-01T00:00:00Z`.
6. Use `POST /jobs/{id}/cancel` before delivery starts. `POST /jobs/{id}/retry` requeues failed generation or returns a confirmed publishing failure to review. An uncertain send requires checking the original platform before any further action.

## Job types and reporting

| Request | Result |
| --- | --- |
| `{"kind":"campaign","brief":"January specials","count":3}` | A strategy and three proposed posts. Optional `slots` entries have `at` and an integer `score` from 0 to 100. OR-Tools chooses one slot per distinct day. Promote an entry with `POST /jobs/{id}/posts/0?asset_id=<uuid>` for independent validation and review. |
| `{"kind":"image","brief":"Espresso in morning light","image_mode":"fast"}` | A private asset. Modes are `fast`, `quality`, `local` and `poster`. A poster uses the brief as its headline and requires an image ID. |
| `{"kind":"video","brief":"Morning espresso","narration":"Start your morning here."}` | A vertical title reel. The background image ID and narration are optional. |
| `{"kind":"insights","brief":"Which topics recur?"}` | Analysis of reported outcomes, review history and repeated topics from customer messages. |
| `GET /jobs?kind=reply&status=escalated` | Owner inbox filtered by task and status. Other filters include `offset` and `limit`. |
| `POST /memory` | Save an explicit preference with `category`, `content` and optional `expires_at`. Read with `GET /memory` and forget with `DELETE /memory/{id}`. |
| `POST /outcomes` | Record a metric increment with unique `source_id` UUID, optional `job_id`, `metric`, `value` and `observed_at`. Use `POST /jobs/{id}/metrics` for Instagram engagement and reach snapshots. |
| `GET /dashboard/briefing` | Owner briefing, previous-period comparison, urgent conversations and decisions. |
| `GET /policy` | Current policy and revision. Use `PUT /policy` for versioned updates. |
| `GET /jobs/{id}/history` | Revision family and delivery authorization audit. |
| `GET /dashboard` | Counts and token usage from up to 500 recent jobs and 500 outcomes, plus verified style preferences. |
| `GET /learning` | Evidence, provisional patterns, conflicts, verified updates and discard counts. |
| `POST /memory/search` | Search task-specific text and visual examples using a prompt and optional reference asset. |

## Instagram

Use an Instagram professional account with Instagram Login, a valid access token and permissions for publishing, comments and messages. Set `META_ACCOUNTS` on Render and the worker to a single-line JSON object keyed by business UUID. Each account must belong to one business.

```json
{"<business-uuid>":{"account_id":"<instagram-user-id>","token":"<access-token>"}}
```

On Render set `META_APP_SECRET` and `META_VERIFY_TOKEN`, configure the callback `/webhooks/instagram` and subscribe to comments and messages. The API checks signatures, maps accounts, masks email addresses and phone numbers, and deduplicates events. Set `private_message_days` on the brand to expire DM contents. The worker checks expiry hourly. Leaving it empty retains messages.

To deliver through Instagram, set `ENABLE_DELIVERY=true` on the worker and explicitly approve with `{"delivery":"instagram"}`. Posts need an attached image or video. The worker checks the profile revision, owner access and account again before sending. Rate limits trigger delayed retries. Ambiguous results enter `uncertain`. Setting `paused` on the brand stops approvals and invalidates earlier approvals.

## Code map

`app/api/` defines owner routes. `app/database/` handles scoped records, storage and queue calls. `app/worker.py` starts workers in `app/workers/`. `app/workflows/orchestrator.py` routes generation and validation. `app/ai/` calls models. `app/intelligence/` handles scheduling, evidence and memory. `app/media/` renders assets. `app/integrations/` receives webhooks and delivers approved content.
