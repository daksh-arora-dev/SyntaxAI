-- Keep this name aligned with SUPABASE_QUEUE in backend/.env.
select pgmq.create('marketing_events');
