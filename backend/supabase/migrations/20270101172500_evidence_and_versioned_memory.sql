-- 15 Continuous learning and 16 evolving memory. Apply after campaigns_inbox_and_creative_sessions.
begin;

create table public.learning_evidence (
    id uuid primary key default gen_random_uuid(),
    business_id uuid not null references public.businesses on delete cascade,
    source_id uuid not null,
    subject_id uuid not null,
    stream text not null check (stream in ('owner','customer','community','content','business')),
    topic text not null,
    scope text not null check (scope in ('all','post','reply','campaign','design','insights')),
    campaign_id uuid,
    positive boolean not null,
    attributed boolean not null default false,
    observed_at timestamptz not null,
    author uuid references auth.users on delete set null,
    foreign key (business_id,campaign_id) references public.marketing_jobs(business_id,id) on delete cascade,
    unique (business_id,source_id)
);
create index learning_recent on public.learning_evidence(business_id,observed_at desc);

-- A single revision token per business protects against late or concurrent worker results.
create table public.learning_state (
    id uuid primary key default gen_random_uuid(),
    business_id uuid unique not null references public.businesses on delete cascade,
    token uuid not null default gen_random_uuid(),
    next_run timestamptz not null default now(),
    evaluated_at timestamptz,
    report jsonb not null default '{}'
);
create index learning_due on public.learning_state(next_run);
insert into public.learning_state(business_id) select business_id from public.brand_profiles;

alter table public.brand_memory
    add column source text not null default 'owner' check (source in ('owner','learned')),
    add column scope text not null default 'all' check (scope in ('all','post','reply','campaign','design','insights')),
    add column topic text,
    add column campaign_id uuid,
    add column asset_id uuid,
    add column counterexample boolean not null default false,
    add column confidence numeric not null default 1 check (confidence between 0 and 1),
    add column pattern_key uuid,
    add column evidence jsonb not null default '{}',
    add column author uuid references auth.users on delete set null,
    add column revision integer not null default 1,
    add column updated_at timestamptz not null default now(),
    add column deleted_at timestamptz,
    add column retired boolean not null default false,
    add foreign key (business_id,campaign_id) references public.marketing_jobs(business_id,id) on delete cascade,
    add unique (business_id,pattern_key);
alter table public.marketing_assets add unique (business_id,id);
alter table public.brand_memory add foreign key (business_id,asset_id)
    references public.marketing_assets(business_id,id);
create index active_memory on public.brand_memory(business_id,updated_at desc)
    where deleted_at is null and not retired;

create table public.memory_versions (
    business_id uuid not null references public.businesses on delete cascade,
    memory_id uuid not null references public.brand_memory on delete cascade,
    revision integer not null,
    snapshot jsonb not null,
    created_at timestamptz not null default now(),
    primary key(memory_id,revision)
);
insert into public.memory_versions(business_id,memory_id,revision,snapshot)
select business_id,id,revision,to_jsonb(m)-'embedding' from public.brand_memory m;

do $$
declare t text;
begin
    foreach t in array array['learning_state','learning_evidence','memory_versions'] loop
        execute format('alter table public.%I enable row level security',t);
        execute format('revoke all on public.%I from public,anon,authenticated,service_role',t);
        execute format('grant select on public.%I to service_role',t);
    end loop;
end $$;
grant insert,delete on public.learning_evidence to service_role;
grant update(next_run) on public.learning_state to service_role;
revoke delete on public.brand_memory from service_role;

create function public.version_memory() returns trigger language plpgsql security definer set search_path='' as $$
begin
    if tg_when='BEFORE' then
        if old.deleted_at is not null then raise sqlstate 'PT409' using message='Deleted memory'; end if;
        new.revision=old.revision+1;
        new.updated_at=now();
        if new.content is distinct from old.content then new.embedding=null; end if;
        if new.deleted_at is not null then
            -- Only the opaque pattern key survives to prevent automatic relearning.
            new.content=''; new.asset_id=null; new.topic=null; new.evidence='{}'; new.embedding=null;
            new.retired=true;
        end if;
        return new;
    end if;
    if new.deleted_at is null then
        insert into public.memory_versions(business_id,memory_id,revision,snapshot)
        values (new.business_id,new.id,new.revision,to_jsonb(new)-'embedding');
    else
        delete from public.memory_versions where business_id=new.business_id and memory_id=new.id;
    end if;
    return null;
end $$;
create trigger memory_revision before update of content,category,asset_id,topic,scope,campaign_id,
    counterexample,confidence,expires_at,retired,deleted_at,evidence,source on public.brand_memory
    for each row execute function public.version_memory();
create trigger memory_created after insert on public.brand_memory
    for each row execute function public.version_memory();
create trigger memory_changed after update on public.brand_memory
    for each row when (new.revision<>old.revision) execute function public.version_memory();
create trigger memory_hook after insert or update of content,retired,deleted_at on public.brand_memory
    for each row execute function public.emit_workflow_event();

create function public.request_learning() returns trigger language plpgsql security definer set search_path='' as $$
declare tenant uuid := coalesce(new.business_id,old.business_id);
begin
    if exists(select 1 from public.businesses where id=tenant) then
        insert into public.learning_state(business_id) values (tenant)
            on conflict (business_id) do update set token=gen_random_uuid(),next_run=now();
    end if;
    return null;
end $$;
create trigger observe_profiles after insert or update on public.brand_profiles
    for each row execute function public.request_learning();
create trigger observe_feedback after insert on public.creative_feedback
    for each row execute function public.request_learning();
create trigger observe_jobs after insert or update of status on public.marketing_jobs
    for each row when (new.kind in ('post','reply')) execute function public.request_learning();
create trigger observe_metrics after insert or update or delete on public.marketing_outcomes
    for each row execute function public.request_learning();
create trigger observe_evidence after insert or delete on public.learning_evidence
    for each row execute function public.request_learning();
create trigger observe_owner_memory after insert or update of content,deleted_at on public.brand_memory
    for each row when (new.source='owner' or new.deleted_at is not null) execute function public.request_learning();

create trigger learning_hook after update of evaluated_at on public.learning_state
    for each row execute function public.emit_workflow_event();
create trigger evidence_hook after insert or delete on public.learning_evidence
    for each row execute function public.emit_workflow_event();

-- Apply a complete evidence pass or none of it. Never overwrite an owner edit or tombstone.
create function public.save_learning(tenant uuid, expected uuid, assessment jsonb, use_vectors boolean)
returns boolean language plpgsql security definer set search_path='' as $$
declare p jsonb; item public.brand_memory; keep uuid[] := '{}';
begin
    update public.learning_state set report=assessment,evaluated_at=now(),next_run=now()+interval '6 hours',
        token=gen_random_uuid() where business_id=tenant and token=expected;
    if not found then return false; end if;
    for p in select value from jsonb_array_elements(assessment->'patterns') loop
        if p->>'state'<>'verified' then continue; end if;
        keep=array_append(keep,(p->>'key')::uuid);
        insert into public.brand_memory as m(business_id,pattern_key,category,source,topic,content,scope,
            campaign_id,confidence,evidence,expires_at,counterexample,asset_id)
        values (tenant,(p->>'key')::uuid,p->>'category','learned',p->>'topic',p->>'content',p->>'scope',
            (p->>'campaign_id')::uuid,(p->>'confidence')::numeric,p->'evidence',
            (p->>'expires_at')::timestamptz,(p->>'counterexample')::boolean,(p->>'asset_id')::uuid)
        on conflict (business_id,pattern_key) do update set
            content=excluded.content,confidence=excluded.confidence,expires_at=excluded.expires_at,
            evidence=excluded.evidence,counterexample=excluded.counterexample,retired=false,
            asset_id=excluded.asset_id
        where m.source='learned' and m.deleted_at is null and
          (m.retired or (m.content,m.confidence,m.expires_at,m.evidence,m.counterexample,m.asset_id)
            is distinct from (excluded.content,excluded.confidence,excluded.expires_at,
                              excluded.evidence,excluded.counterexample,excluded.asset_id))
        returning * into item;
        if found and use_vectors and item.asset_id is not null and exists (
            select 1 from public.marketing_assets where id=item.asset_id and business_id=tenant
            and visual is null and mime='image/jpeg') then
            perform public.enqueue_marketing(tenant,'visual:'||item.asset_id::text,
                'index',jsonb_build_object('asset_id',item.asset_id));
        end if;
        if item.id is not null and use_vectors and item.embedding is null then
            perform public.enqueue_marketing(tenant,'memory:'||item.id::text||':'||item.revision::text,
                'index',jsonb_build_object('memory_id',item.id,'revision',item.revision));
        end if;
    end loop;
    update public.brand_memory set retired=true
        where business_id=tenant and source='learned' and not retired and deleted_at is null
          and not (pattern_key=any(keep));
    return true;
end $$;

-- The previous retention job hard-deleted expired notes. Keep their revision history for owners.
create or replace function public.expire_marketing_data() returns void
language plpgsql set search_path = '' as $$
begin
    delete from public.learning_evidence where observed_at<=now()-interval '90 days';
    update public.brand_memory set retired=true where expires_at<=now() and not retired;
    update public.marketing_jobs j
    set input='{"expired":true}'::jsonb, result=null, reason=null, updated_at=now(),
        status=case when j.status in ('sent','uncertain') then j.status else 'cancelled' end
    from public.brand_profiles p
    where p.business_id=j.business_id and j.kind='reply' and j.input->>'channel'='dm'
        and j.status <> 'sending' and p.data->>'private_message_days' is not null
        and (j.input->>'received_at')::timestamptz
            < now() - make_interval(days => (p.data->>'private_message_days')::int);
end $$;


grant usage on schema extensions to service_role;

-- Small task-specific candidate sets. Always apply permissions before computing similarity.
create function public.memory_candidates(tenant uuid, task text, campaign uuid, reference_id uuid,
                                         query_vector extensions.vector, search_text text default null)
returns jsonb language sql stable set search_path=public,extensions as $$
with permitted as (
    select m.*,a.visual,a.label
    from public.brand_memory m
    left join public.marketing_assets a on a.business_id=m.business_id and a.id=m.asset_id
    where m.business_id=tenant and m.deleted_at is null and not m.retired
       and (m.expires_at is null or m.expires_at>now())
       and (m.campaign_id is null or m.campaign_id=campaign)
       and m.scope in ('all',task)
       and (m.source='owner' or not exists (
           select 1 from public.brand_memory o where o.business_id=m.business_id and o.source='owner'
             and o.topic=m.topic and o.scope in ('all',task) and (o.campaign_id is null or o.campaign_id=campaign)
             and o.deleted_at is null and not o.retired and (o.expires_at is null or o.expires_at>now())))
), scored as (
    select m.id,m.category,m.topic,m.content,m.source,m.scope,m.confidence,m.updated_at,m.revision,
           m.counterexample,m.asset_id,m.label,m.campaign_id,m.evidence->>'latest' as last_observed,
           case when query_vector is not null and m.embedding is not null
             then 1-(m.embedding <=> query_vector) end as semantic,
           case when ref.visual is not null and m.visual is not null
             then 1-(m.visual <=> ref.visual) end as visual_similarity
    from permitted m left join public.marketing_assets ref
        on ref.business_id=tenant and ref.id=reference_id
), best as (
    (select * from scored order by greatest(semantic,visual_similarity) desc nulls last,updated_at desc limit 60)
    union
    (select * from scored order by updated_at desc limit 60)
    union
    (select * from scored where search_text is not null
     order by ts_rank(to_tsvector('simple',content),plainto_tsquery('simple',search_text)) desc,updated_at desc limit 60)
)
select coalesce(jsonb_agg(to_jsonb(best)),'[]'::jsonb) from best;
$$;
-- Retire the earlier unscoped search path.
revoke execute on function public.match_brand from service_role;
revoke execute on function public.request_learning,public.version_memory,public.save_learning,
    public.memory_candidates from public,anon,authenticated;
grant execute on function public.save_learning,public.memory_candidates to service_role;
commit;
