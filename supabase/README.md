# Supabase

The first migration prepares pgvector and Supabase Queues. Apply it only when a Supabase development project is ready. No database changes happen when the API starts.

## Next migrations

1. Add businesses and memberships referencing Supabase Auth users. Enable RLS and define membership policies in the same migration as each exposed table.
2. Add verified events with a unique key on business, source and external ID. Connect the ingestion transaction to the queue. Save private payloads in scoped records.
3. Add products, inbox threads, assets, draft versions, reviews and a delivery ledger. Keep each delivery action ID unique.
4. Add policy versions, session feedback, evidence and multimodal memory. Store text and image embeddings separately with the dimensions of the configured models.
5. Add outcomes, workflow traces and cost records for the queries in `monitoring/`.

Use private Storage buckets with business-scoped object policies. Secret keys belong on the server. Workers that bypass RLS must explicitly enforce business scope.
