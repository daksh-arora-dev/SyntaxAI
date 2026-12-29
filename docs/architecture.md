# Architecture map

Each number matches a diagram in the Applied AI Club architecture guide. The 17 packages share one FastAPI and worker codebase. Use Supabase Queues and native Python workers for background work, including delivery.

| Diagram | Python package | Responsibility |
| --- | --- | --- |
| 01 | [`sources/`](../apps/backend/marketing_manager/modules/sources/) | Collect brand details, owner input and external events. |
| 02 | [`ingestion/`](../apps/backend/marketing_manager/modules/ingestion/) | Check incoming events before storage or routing. |
| 03 | [`data/`](../apps/backend/marketing_manager/modules/data/) | Keep current facts, history and assets separate for each business. |
| 04 | [`event_queue/`](../apps/backend/marketing_manager/modules/event_queue/) | Hand verified events to Python workers using Supabase Queues. |
| 05 | [`orchestrator/`](../apps/backend/marketing_manager/modules/orchestrator/) | Route tasks and assemble permitted context with native Python. |
| 06 | [`marketing/`](../apps/backend/marketing_manager/modules/marketing/) | Plan campaigns and create editable drafts. |
| 07 | [`engagement/`](../apps/backend/marketing_manager/modules/engagement/) | Understand customer messages and draft replies. |
| 08 | [`session/`](../apps/backend/marketing_manager/modules/session/) | Keep creative edits scoped to the current task. |
| 09 | [`validation/`](../apps/backend/marketing_manager/modules/validation/) | Check drafts and authorize only the reviewed version. |
| 10 | [`dashboard/`](../apps/backend/marketing_manager/modules/dashboard/) | Support the owner dashboard and review inbox. |
| 11 | [`rejections/`](../apps/backend/marketing_manager/modules/rejections/) | Return rejected work to its original generator. |
| 12 | [`policy/`](../apps/backend/marketing_manager/modules/policy/) | Keep owner rules authoritative and versioned. |
| 13 | [`execution/`](../apps/backend/marketing_manager/modules/execution/) | Recheck approved actions and recover from delivery failures. |
| 14 | [`outcomes/`](../apps/backend/marketing_manager/modules/outcomes/) | Connect delivery to business and customer outcomes. |
| 15 | [`learning/`](../apps/backend/marketing_manager/modules/learning/) | Evaluate evidence before changing lasting preferences. |
| 16 | [`memory/`](../apps/backend/marketing_manager/modules/memory/) | Manage brand, audience, community, performance and decision memory. |
| 17 | [`monitoring/`](../apps/backend/marketing_manager/modules/monitoring/) | Track quality, privacy, reliability and spend per business. |

## How the pieces fit

1. An incoming Instagram message reaches [webhooks](../apps/backend/marketing_manager/api/routes/webhooks.py). Ingestion verifies the sender, identifies the business, strips unnecessary private data and detects duplicate events.
2. Persist the checked record and enqueue a [WorkflowEvent](../apps/backend/marketing_manager/core/contracts.py) in the same transaction. The [event worker](../apps/backend/marketing_manager/workers/events.py) sends the reference to the orchestrator.
3. The orchestrator gathers scoped facts, policy, session edits and memory. Engagement drafts a reply. A campaign request follows the marketing path instead.
4. Validation sends drafts to [owner review](../apps/web/src/app/reviews/page.tsx). Keep automatic replies off for the MVP. Route sensitive issues to a person and send rejected versions back for correction.
5. The delivery worker resolves the approved version and checks facts, permissions and cancellation again. Record the platform result against a unique action ID. Reconcile timeouts before retrying.
6. Feed outcomes back through ingestion. Learning checks the evidence before changing memory. Owner locks take precedence over inferred preferences.

## Frontend ownership

| Web routes | Backend packages |
| --- | --- |
| `/brand`, `/settings`, `/memory` | sources, policy, memory |
| `/dashboard` | dashboard, outcomes, monitoring |
| `/campaigns`, `/calendar`, `/studio` | marketing, session, execution |
| `/inbox`, `/reviews` | engagement, dashboard, validation, rejections |

The API handles requests and the workers handle background jobs. Keep business decisions in `modules/` so both entry points enforce the same rules.
