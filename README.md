# AI Marketing Manager

Applied AI Club · Hackathon starter

This repository contains a Next.js workspace, a FastAPI service and a Remotion template. The [architecture map](docs/architecture.md) links the 17 diagrams in the project guide to the Python packages that will implement them.

## Project layout

```text
apps/
  web/                        Next.js, TypeScript, Tailwind and shadcn/ui configuration
    src/app/                  Dashboard, campaigns, calendar, studio, inbox and owner controls
    src/components/           Shared layouts and UI primitives
    src/lib/                  API, Supabase client and navigation
  backend/                    FastAPI service and Python workers managed by uv
    marketing_manager/
      api/                    HTTP entry point and route placeholders
      core/                   Settings, authentication boundary and Pydantic contracts
      modules/                17 workflow packages from the architecture guide
      ai/                     Model adapters and versioned prompts
      integrations/           Supabase and Instagram adapters
      workers/                Event, media and delivery job entry points
    templates/                HTML/CSS layouts for graphic rendering
    tests/                    Pytest unit and integration directories
  video/                      Remotion composition and preview entry point
supabase/                     SQL migrations and monitoring queries
infra/                        Hosting and Cloudflare Tunnel notes
tools/postman/                Importable API collection
docs/                         Architecture and model assignments
```

## Local development

Use Node.js 24, pnpm 11, Python 3.12 and uv. Run these commands from the repository root in separate terminals. The starter pages and health endpoint need no credentials.

### Web workspace

```powershell
pnpm install
pnpm dev
```

Open [the workspace](http://localhost:3000). The dashboard has an empty chart state. The calendar shows a month view. The studio lets you edit and move a headline in memory. Other sections mark where features will go.

### API

```powershell
Set-Location apps/backend
uv sync --python 3.12
uv run uvicorn marketing_manager.api.main:app --reload
```

Open [API documentation](http://127.0.0.1:8000/docs) or import the [Postman collection](tools/postman/marketing.postman_collection.json). Only `GET /health` is implemented. The [Docker setup](infra/README.md) provides a second way to run the API.

### Video

After the workspace install, run `pnpm dev:video` to preview a five-second vertical title in Remotion Studio.

## Integration status

The workflow modules, workers and provider adapters describe their responsibilities in docstrings. The [Supabase migrations](supabase/README.md) prepare extensions and one queue. Business tables, RLS policies, live workflows, automated tests and deployment still need implementation.

Copy [the backend example](apps/backend/.env.example) to `apps/backend/.env` and [the web example](apps/web/.env.example) to `apps/web/.env.local` as integrations are added. Keep provider secrets on the server. See [model assignments](docs/models.md) for the intended runtime of each task.

The hackathon budget target is ₹0. The starter does not make inference requests, schedule publishing or provision hosted resources. Free usage depends on account limits when providers are connected.
