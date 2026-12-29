-- Apply after the businesses, pgvector and pgmq migrations.
begin;

insert into storage.buckets (id, name, public)
values ('marketing-assets', 'marketing-assets', false)
on conflict (id) do nothing;

create table public.brand_profiles (
    business_id uuid primary key references public.businesses on delete cascade,
    data jsonb not null,
    revision uuid not null default gen_random_uuid(),
    updated_at timestamptz not null default now()
);

create table public.marketing_assets (
    id uuid primary key,
    business_id uuid not null references public.businesses on delete cascade,
    path text unique not null,
    label text not null,
    mime text not null,
    visual extensions.vector(768),
    created_at timestamptz not null default now()
);

create table public.brand_memory (
    id uuid primary key default gen_random_uuid(),
    business_id uuid not null references public.businesses on delete cascade,
    category text not null,
    content text not null,
    embedding extensions.vector(768),
    expires_at timestamptz,
    created_at timestamptz not null default now()
);

-- Each revision is a separate row. The API can only change its lifecycle fields.
create table public.marketing_jobs (
    id uuid primary key default gen_random_uuid(),
    business_id uuid not null references public.businesses on delete cascade,
    request_key text not null,
    kind text not null check (kind in ('brand','campaign','post','reply','insights','image','video','index')),
    input jsonb not null,
    result jsonb,
    parent_id uuid references public.marketing_jobs,
    version integer not null default 1,
    status text not null check (status in ('queued','running','ready','review','blocked','escalated',
        'quarantined','rejected','approved','cancelled','sending','sent','failed','uncertain')),
    profile_revision uuid,
    reason text,
    attempts integer not null default 0,
    approved_by uuid references auth.users on delete set null,
    scheduled_at timestamptz,
    retry_after timestamptz,
    approved_at timestamptz,
    account_id text,
    delivery_id text,
    delivery_attempts int not null default 0,
    sent_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique (business_id, request_key),
    unique (parent_id)
);
create index marketing_history on public.marketing_jobs (business_id, created_at desc);
create index marketing_due on public.marketing_jobs (scheduled_at) where status='approved';
create index marketing_assets_business on public.marketing_assets (business_id);
create index brand_memory_business on public.brand_memory (business_id);

create table public.marketing_outcomes (
    business_id uuid not null references public.businesses on delete cascade,
    source_id text not null,
    job_id uuid references public.marketing_jobs on delete cascade,
    metric text not null,
    value numeric not null,
    observed_at timestamptz not null,
    primary key (business_id,source_id)
);

grant select on public.business_members to service_role;

-- Service-only writes prevent forged approvals or unverified queue entries via REST.
do $$
declare t text;
begin
    foreach t in array array['brand_profiles','marketing_assets','brand_memory',
                              'marketing_jobs','marketing_outcomes'] loop
        execute format('alter table public.%I enable row level security', t);
        execute format('revoke all on public.%I from public,anon,authenticated', t);
        execute format('grant select,insert,update,delete on public.%I to service_role', t);
    end loop;
end $$;

create function public.enqueue_marketing(
    tenant uuid, dedupe_key text, task text, payload jsonb,
    previous uuid default null, quarantine boolean default false
) returns public.marketing_jobs language plpgsql security definer set search_path = '' as $$
declare
    item public.marketing_jobs;
    prior public.marketing_jobs;
begin
    perform pg_advisory_xact_lock(hashtextextended(tenant::text || dedupe_key, 0));
    select * into item from public.marketing_jobs
        where business_id=tenant and request_key=dedupe_key;
    if found then
        if task <> item.kind or (previous is distinct from item.parent_id)
           or (task <> 'reply' and item.input <> payload) then
            raise sqlstate 'PT409' using message='Key already used';
        end if;
        return item;
    end if;
    if previous is not null then
        select * into prior from public.marketing_jobs
        where business_id=tenant and id=previous and kind=task for update;
        if not found or prior.status not in ('review','blocked','escalated','approved') then
            raise sqlstate 'PT409' using message='Version no longer editable';
        end if;
        update public.marketing_jobs set status='rejected', reason=payload->>'feedback',
            updated_at=now() where id=previous;
    end if;
    insert into public.marketing_jobs(business_id,request_key,kind,input,parent_id,version,status)
    values(tenant,dedupe_key,task,payload,previous,coalesce(prior.version,0)+1,
           case when quarantine then 'quarantined' else 'queued' end)
    returning * into item;
    if not quarantine then
        perform pgmq.send('marketing_events',jsonb_build_object('id',item.id));
    end if;
    return item;
end $$;

-- A crashed worker's message becomes visible again. attempts fences stale completions.
create function public.claim_marketing() returns jsonb language plpgsql security definer set search_path = '' as $$
declare
    msg record;
    item public.marketing_jobs;
begin
    select * into msg from pgmq.read('marketing_events',900,1);
    if not found then return null; end if;
    update public.marketing_jobs set attempts=attempts+1,updated_at=now(),
        status=case when attempts>=3 then 'failed' else 'running' end
        where id=(msg.message->>'id')::uuid
          and (status='queued' or (status='running' and updated_at<=now()-interval '15 minutes'))
        returning * into item;
    if not found or item.status='failed' then
        perform pgmq.delete('marketing_events',msg.msg_id);
        return null;
    end if;
    return jsonb_build_object('message_id',msg.msg_id,'job',to_jsonb(item));
end $$;

create function public.ack_marketing(message_id bigint) returns boolean
language sql security definer set search_path = '' as $$
    select pgmq.delete('marketing_events',message_id);
$$;

-- Never automatically repeat a send whose result was lost.
create function public.claim_delivery() returns jsonb language plpgsql set search_path = '' as $$
declare item public.marketing_jobs;
begin
    update public.marketing_jobs set status='uncertain',reason='Check Instagram before retrying',
        updated_at=now() where status='sending' and updated_at<now()-interval '15 minutes';
    select * into item from public.marketing_jobs
    where status='approved' and account_id is not null and scheduled_at<=now()
        and (retry_after is null or retry_after<=now())
    order by (kind='reply') desc,scheduled_at for update skip locked limit 1;
    if not found then return null; end if;
    if not exists (select 1 from public.business_members where user_id=item.approved_by
            and business_id=item.business_id and role='owner')
        or not exists (select 1 from public.brand_profiles where business_id=item.business_id
            and revision=item.profile_revision) then
        update public.marketing_jobs set status='blocked',reason='Profile or access changed',
            updated_at=now() where id=item.id;
        return null;
    end if;
    update public.marketing_jobs set status='sending',delivery_attempts=delivery_attempts+1,
        updated_at=now() where id=item.id;
    return to_jsonb(item);
end $$;

create function public.retry_marketing(tenant uuid, job uuid)
returns public.marketing_jobs language plpgsql security definer set search_path = '' as $$
declare item public.marketing_jobs;
begin
    update public.marketing_jobs set status='queued', attempts=0, reason=null, updated_at=now()
    where business_id=tenant and id=job and status='failed' and approved_at is null
    returning * into item;
    if not found then
        raise sqlstate 'PT409' using message='Only failed generation jobs can be retried';
    end if;
    perform pgmq.send('marketing_events',jsonb_build_object('id',job));
    return item;
end $$;

create function public.match_brand(tenant uuid, query_vector extensions.vector, visual_search boolean)
returns jsonb language plpgsql set search_path = public,extensions as $$
begin
    if visual_search then
        return (select jsonb_agg(r) from (
            select id,label from public.marketing_assets where business_id=tenant and visual is not null
            order by visual <=> query_vector limit 4) r);
    end if;
    return (select jsonb_agg(r) from (
        select id,category,content from public.brand_memory where business_id=tenant
        and embedding is not null and (expires_at is null or expires_at>now())
        order by embedding <=> query_vector limit 6) r);
end $$;

-- Retain the event ID for deduplication, even after the owner's retention window.
create function public.expire_marketing_data() returns void
language plpgsql set search_path = '' as $$
begin
    delete from public.brand_memory where expires_at <= now();
    update public.marketing_jobs j
    set input='{"expired":true}'::jsonb, result=null, reason=null, updated_at=now(),
        status=case when j.status in ('sent','uncertain') then j.status else 'cancelled' end
    from public.brand_profiles p
    where p.business_id=j.business_id and j.kind='reply' and j.input->>'channel'='dm'
        and j.status <> 'sending' and p.data->>'private_message_days' is not null
        and (j.input->>'received_at')::timestamptz
            < now() - make_interval(days => (p.data->>'private_message_days')::int);
end $$;

revoke execute on function public.expire_marketing_data from public, anon, authenticated;
grant execute on function public.expire_marketing_data to service_role;

revoke execute on function public.enqueue_marketing, public.retry_marketing, public.claim_marketing, public.ack_marketing,
    public.claim_delivery, public.match_brand from public, anon, authenticated;
grant execute on function public.enqueue_marketing, public.retry_marketing, public.claim_marketing, public.ack_marketing,
    public.claim_delivery, public.match_brand to service_role;
commit;
