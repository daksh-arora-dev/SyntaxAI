# Deployment layout

| Target | Source | Configuration |
| --- | --- | --- |
| Vercel | `apps/web` | Use the pnpm workspace and the web public environment variables. |
| Render | `apps/backend` | Build with the included Dockerfile. Use `/health` for the HTTP process. |
| Supabase | `supabase/` | Manage PostgreSQL, pgvector, Auth, Storage, RLS and Queues here. |
| Laptop | `apps/backend/marketing_manager/workers/`, `apps/video/` | Run Python workers, local inference and rendering here when connected. |
| Cloudflare | `cloudflare/` | Configure access to local inference only if a remote backend needs it. |

For a local API container run `docker compose up --build api` from the repository root. The container only includes core Python dependencies. The local inference URL in the environment example assumes a host process. Inside Docker, use a host address reachable from the container.

No hosting resources are provisioned. Check account limits before enabling hosted workflows.
