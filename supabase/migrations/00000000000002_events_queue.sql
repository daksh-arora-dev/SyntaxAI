-- Keep this name aligned with SUPABASE_QUEUE in apps/backend/.env.
select pgmq.create('marketing_events');
