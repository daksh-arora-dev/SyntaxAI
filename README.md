# AI Marketing Manager

The [frontend](frontend/) contains the Next.js dashboard, calendar and graphic editor. The [backend](backend/) contains the Python API, Supabase migrations and Remotion renderer.

## Run locally

Use Node.js 24, pnpm 11, Python 3.12 and uv. Run `pnpm install` once at the project root. Start each service you need in its own terminal from that same folder.

| Command | Opens |
| --- | --- |
| `pnpm dev` | [Frontend](http://localhost:3000) |
| `pnpm dev:api` | FastAPI with [API docs](http://127.0.0.1:8000/docs) and [health status](http://127.0.0.1:8000/health). uv installs Python dependencies on first use. |
| `pnpm dev:video` | Remotion Studio with a five-second title preview |

The starter pages and `GET /health` run locally without credentials. The calendar shows a month view, the studio lets you edit and move a headline, and the dashboard shows an empty chart. The other screens are placeholders. Follow the [Supabase setup](backend/README.md#business-access) to use `GET /businesses` with a signed-in user.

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
