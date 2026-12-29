# AI Marketing Manager

The [frontend](frontend/) contains the Next.js dashboard, calendar and graphic editor. The [backend](backend/) contains the Python API, Supabase migrations and Remotion renderer.

## Run locally

Use Node.js 24, pnpm 11, Python 3.12 and uv. Run `pnpm install` once at the project root. Start each service you need in its own terminal from that same folder.

| Command | Opens |
| --- | --- |
| `pnpm dev` | [Frontend](http://localhost:3000) |
| `pnpm dev:api` | FastAPI with [API docs](http://127.0.0.1:8000/docs) and [health status](http://127.0.0.1:8000/health). uv installs Python dependencies on first use. |
| `pnpm dev:video` | Remotion Studio with a five-second title preview |

## Connect Supabase

1. Apply the [business access migration](backend/supabase/migrations/20261229170129_businesses_memberships_and_access.sql) once in the Supabase SQL editor.
2. In Supabase Auth, enable email and password signups. For local development, allow `http://localhost:3000/` as a redirect URL and use that origin to open the app. Add the deployed frontend URL when hosting it.
3. Use the same Supabase project URL and publishable key in both files. Fill in any existing files or start from the [frontend](frontend/.env.example) and [backend](backend/.env.example) examples.

| File | Project URL | Publishable key |
| --- | --- | --- |
| `frontend/.env.local` | `NEXT_PUBLIC_SUPABASE_URL` | `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` |
| `backend/.env` | `SUPABASE_URL` | `SUPABASE_PUBLISHABLE_KEY` |

Restart both services after changing settings. The browser calls `NEXT_PUBLIC_API_URL` (default `http://127.0.0.1:8000`). For another frontend host or port, add its origin to `FRONTEND_ORIGINS` in `backend/.env`.

Choose **Create an account**. If email confirmation is enabled, open the link in the same browser or sign in after confirming. Create your first business to open the workspace. Use the header to switch businesses, add another, or sign out.

## Where to work

```text
frontend/
  app/          Next.js pages, one folder per screen
  components/   Shared interface elements
  lib/          Navigation, API and Supabase clients

backend/
  app/          FastAPI code, settings and data models
  supabase/     Database migrations
  video/        Remotion project
  tests/        Postman collection and future Python tests
```

Open [the home page](frontend/app/page.tsx) to edit the workspace or [the API entry point](backend/app/main.py) to add an endpoint. The [backend guide](backend/README.md) covers the planned workflows, AI models and deployment.
