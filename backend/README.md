# Backend

[main.py](app/main.py) starts FastAPI. [config.py](app/config.py) reads settings from `backend/.env`. [schemas.py](app/schemas.py) defines the queue event and reviewed action that future workers will use.

Run `pnpm dev:api` at the repository root, or run `uv run uvicorn app.main:app --reload` from `backend/`. For Docker, use `docker compose up --build api` at the root. Import the [Postman collection](tests/marketing.postman_collection.json) to call `GET /health`.

## Business access

1. After creating your Supabase project, run the [business access migration](supabase/migrations/20261229170129_businesses_memberships_and_access.sql) once in the SQL editor. It depends only on Supabase Auth. The earlier migrations set up vectors and queues for future workflows.
2. Set `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` in `backend/.env` and restart the API. The [frontend setup](../README.md#connect-supabase) covers email confirmation and allowed origins.
3. In Postman set the local `accessToken` variable to a signed-in user's Supabase access token and send **My businesses**. In Swagger UI, use **Authorize** and enter the same token.

`GET /businesses` accepts `Authorization: Bearer <access_token>`. FastAPI verifies the token with Supabase Auth, then uses it to read the caller's memberships under row-level security. The response is an array sorted by business name, with `id`, `name`, `role` and `created_at` for each business. A user with no memberships receives `[]`. A missing or expired token returns `401`.

`POST /businesses` takes the same bearer token and a JSON body like `{"name": "Coffee House"}`. FastAPI calls the `create_business` database function with the user's token. The database creates the business and its owner membership in one transaction. The endpoint returns `201` with `{"id": "<uuid>"}`. The frontend reloads memberships and selects that ID. Owners can rename their businesses. Additional memberships require a database administrator until invitations are implemented.

## Planned workflows

The diagram numbers refer to the Applied AI Club architecture guide. These workflows are planned features. Add code to `app/` as each feature is implemented.

| Area | Diagrams | What happens |
| --- | --- | --- |
| Onboarding and intake | 01–04 | Collect brand references and verify incoming events. Resolve the business, protect private data, isolate customer text and reject duplicates. Save each accepted event and queue its reference in one transaction. |
| Routing and drafts | 05–08 | A Python worker gathers live facts, policy, memory and session edits. It chooses between campaign planning and customer replies. Keep creative edits local to the current session. |
| Owner review | 09–12 | Check facts, privacy and locked rules. Require owner approval for the exact version and schedule. Send sensitive cases to a person. After three failed revisions, ask for a manual edit. |
| Delivery and results | 13–14 | Recheck permission, version, cancellation and live facts. Use a unique action ID for each delivery. Resolve uncertain Instagram delivery status before retrying. Route results back through intake. |
| Learning and monitoring | 15–17 | Check independent evidence before Bayesian preference updates. Retrieve permitted text and images for the current business. Respect owner locks and deletions. Track quality, failures, usage and cost. |

## Database

Use private Storage buckets scoped to each business. Keep a unique key on business, source and external event ID. Store approved versions and delivery records separately. Use separate vector spaces for text and images, and expire private data with their embeddings. Group operational reports by business and time window and keep private messages out of logs.

## AI and media

Use the [backend environment example](.env.example) for server credentials and model IDs. Put public browser settings in `frontend/.env.local` using the [frontend example](../frontend/.env.example). The table records intended model choices. Confirm deployment IDs in each account or local runtime before connecting it.

| Work | Intended model or tool | Setting |
| --- | --- | --- |
| Reasoning, campaign planning, business intelligence | GPT-OSS 120B on Groq | `GROQ_REASONING_MODEL` |
| Brand analysis, copy, humour and replies | Qwen 3.8 27B on Groq | `GROQ_WRITING_MODEL` |
| Rejection analysis | GPT-OSS 20B on Groq | `GROQ_REJECTION_MODEL` |
| Comment classification and sentiment | Qwen 3.5 2B through Ollama | `OLLAMA_CLASSIFIER_MODEL` |
| Text retrieval | EmbeddingGemma 300M | `TEXT_EMBEDDING_MODEL` |
| Visual similarity | SigLIP | `IMAGE_EMBEDDING_MODEL` |
| Image generation | FLUX.2 Klein 4B on Cloudflare | `CLOUDFLARE_QUALITY_MODEL` |
| Fast image drafts | FLUX.1 Schnell on Cloudflare | `CLOUDFLARE_FAST_MODEL` |
| Local fallback | Stable Diffusion 1.5 via stable-diffusion.cpp | `SD_CPP_BINARY`, `SD_MODEL_PATH` |
| Speech | Piper TTS | `PIPER_BINARY`, `PIPER_VOICE_PATH` |
| Video | Remotion and FFmpeg | `FFMPEG_BINARY` |

From `backend/`, run `uv sync --extra integrations` for the Supabase and Groq SDKs. Combine extras as needed. The `analytics` extra includes scikit-learn and OR-Tools, `media` includes Pillow and Playwright, and `local` includes Ollama and embedding libraries. Browser binaries, local runtimes and model weights require separate installation.

## Deployment plan

Use `frontend/` for Vercel and `backend/` for the Render API container with `/health` as its health check. Run local inference and [video rendering](video/) on the laptop. If a remote worker needs access to local inference, restrict the Cloudflare Tunnel to the required operations and protect it with a Cloudflare Access service token. Keep credentials on the server.

The hackathon budget target is ₹0. Hosted usage depends on each provider's free allowance.
