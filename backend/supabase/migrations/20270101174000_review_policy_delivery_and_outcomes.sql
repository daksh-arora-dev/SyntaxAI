-- Blocks 09–14. Run after 20270101172500_evidence_and_versioned_memory.sql.
begin;

alter table public.brand_profiles
    add column policy jsonb not null default '{}',
    add column policy_version integer not null default 0,
    add column policy_author uuid references auth.users on delete set null;

create table public.policy_versions (
    id uuid unique not null default gen_random_uuid(),
    business_id uuid not null references public.businesses on delete cascade,
    version integer not null,
    policy jsonb not null,
    author uuid references auth.users on delete set null,
    created_at timestamptz not null default now(),
    primary key (business_id,version)
);
insert into public.policy_versions(business_id,version,policy)
select business_id,0,policy from public.brand_profiles;

create function public.save_policy(tenant uuid, actor uuid, expected integer, rules jsonb)
returns integer language plpgsql security definer set search_path='' as $$
declare v integer;
begin
    if not exists(select 1 from public.business_members where business_id=tenant and user_id=actor and role='owner')
    then raise sqlstate 'PT409' using message='Owner access changed'; end if;
    update public.brand_profiles set policy=rules,policy_author=actor,policy_version=policy_version+1,
        updated_at=now(),revision=gen_random_uuid()
    where business_id=tenant and policy_version=expected returning policy_version into v;
    if not found then raise sqlstate 'PT409' using message='Stale policy'; end if;
    insert into public.policy_versions(business_id,version,policy,author) values (tenant,v,rules,actor);
    return v;
end $$;

create table public.owner_decisions (
    id uuid primary key default gen_random_uuid(),
    business_id uuid not null references public.businesses on delete cascade,
    author uuid references auth.users on delete set null,
    assignee uuid references auth.users on delete set null,
    action text not null check (action in ('investigate','task','experiment','resolve','campaign')),
    title text not null,
    job_id uuid,
    pattern_key uuid,
    goal text,
    learning_topic text,
    due_at timestamptz,
    status text not null default 'open' check (status in ('open','active','resolved','cancelled')),
    resolution text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    foreign key (business_id,job_id) references public.marketing_jobs(business_id,id) on delete cascade,
    unique (business_id,id)
);
create index owner_tasks on public.owner_decisions(business_id,status,due_at);

alter table public.marketing_outcomes
    add column id uuid unique not null default gen_random_uuid(),
    add column source text not null default 'owner',
    add column customer_id uuid,
    add column decision_id uuid,
    add column window_start timestamptz,
    add column currency text,
    add column follow_up boolean not null default false,
    add column created_at timestamptz not null default now(),
    add constraint outcome_window check (window_start<=observed_at),
    add foreign key (business_id,decision_id) references public.owner_decisions(business_id,id);
update public.marketing_outcomes set source='instagram' where source_id like 'instagram:%';
create index outcomes_by_time on public.marketing_outcomes(business_id,observed_at desc);
create index outcomes_by_decision on public.marketing_outcomes(business_id,decision_id);
create index outcomes_by_customer on public.marketing_outcomes(business_id,customer_id,observed_at)
    where customer_id is not null;

create function public.queue_outcome_review() returns trigger language plpgsql security definer set search_path='' as $$
begin
    perform public.enqueue_marketing(new.business_id,'outcome:'||new.source_id,'insights',
        jsonb_build_object('brief','Review this measured outcome and recommend an owner follow-up.',
            'outcome_id',new.source_id,'decision_id',new.decision_id));
    return null;
end $$;
create trigger outcome_review after insert on public.marketing_outcomes
    for each row when (new.follow_up) execute function public.queue_outcome_review();

alter table public.marketing_jobs
    add column approval_id uuid,
    add column approval_mode text check (approval_mode in ('owner','faq')),
    add column approval_digest text,
    add column risk text check (risk in ('low','standard','human','blocked')),
    add column container_id text,
    add column dispatched_at timestamptz,
    add column recovery_checks integer not null default 0,
    add column recovery_at timestamptz,
    add column reconciliation jsonb,
    add column correction jsonb;
create unique index unique_approval on public.marketing_jobs(approval_id) where approval_id is not null;
create index pending_recovery on public.marketing_jobs(recovery_at) where status='uncertain';
create index owner_review_queue on public.marketing_jobs(business_id,status,updated_at desc);

-- Do not duplicate captions, DM bodies or recipients into long-lived audit history.
create table public.delivery_history (
    id uuid primary key default gen_random_uuid(),
    business_id uuid not null references public.businesses on delete cascade,
    job_id uuid not null,
    version integer not null,
    approval_id uuid,
    approval_digest text,
    actor uuid references auth.users on delete set null,
    mode text,
    status text not null,
    risk text,
    attempts integer not null,
    scheduled_at timestamptz,
    external_id text,
    created_at timestamptz not null default now(),
    foreign key (business_id,job_id) references public.marketing_jobs(business_id,id) on delete cascade
);
create index history_by_job on public.delivery_history(business_id,job_id,created_at desc);

create function public.delivery_digest(j public.marketing_jobs)
returns text language sql stable set search_path='' set timezone='UTC' as $$
    select encode(sha256(convert_to(jsonb_build_array(j.business_id,j.id,j.kind,j.version,j.input,
        j.result,j.profile_revision,j.approved_by,j.approved_at,j.approval_id,j.approval_mode,
        j.account_id,j.scheduled_at,j.thread_id)::text,'UTF8')),'hex')
$$;

-- Preserve earlier exact approvals. Older approvals still pass the live release checks.
update public.marketing_jobs set approval_id=gen_random_uuid(), approval_mode='owner',
    risk=coalesce(risk,'standard') where approved_at is not null and status in ('approved','sending','uncertain','failed','sent');
update public.marketing_jobs j set approval_digest=public.delivery_digest(j) where j.approval_id is not null;

create function public.guard_authorization() returns trigger language plpgsql security definer set search_path='' as $$
declare p public.brand_profiles; used integer;
begin
    if new.status not in ('approved','sending') then return new; end if;
    if tg_op='UPDATE' and old.status in ('approved','sending') then
        if new.status='sending' and old.status='approved' then
            new.dispatched_at=null; new.container_id=null;
        end if;
        if old.approval_digest is null or new.approval_digest is distinct from old.approval_digest
            or public.delivery_digest(new)<>old.approval_digest then
            raise sqlstate 'PT409' using message='Approved payload changed';
        end if;
        return new;
    end if;
    if new.status<>'approved' or new.approved_by is null or new.approved_at is null
        or new.scheduled_at is null or nullif(btrim(new.result->>'text'),'') is null
        or not exists(select 1 from public.business_members where business_id=new.business_id
                      and user_id=new.approved_by and role='owner') then
        raise sqlstate 'PT409' using message='Missing authorization';
    end if;
    select * into p from public.brand_profiles where business_id=new.business_id for update;
    if not found or p.revision is distinct from new.profile_revision or (p.data->>'paused')::boolean
       or (p.policy->>'paused')::boolean then
        raise sqlstate 'PT409' using message='Profile changed or paused';
    end if;
    new.approval_mode=coalesce(new.approval_mode,'owner');
    if new.approval_mode='faq' then
        select count(*) into used from public.marketing_jobs
          where business_id=new.business_id and approval_mode='faq' and approved_at>now()-interval '24 hours';
        if new.kind<>'reply' or new.risk is distinct from 'low' or new.version<>1
            or new.approved_by is distinct from p.policy_author
            or not coalesce((p.policy->>'auto_replies')::boolean,false)
            or used>=coalesce((p.policy->>'daily_limit')::int,0)
            or new.account_id is null
            or not exists(select 1 from public.customer_threads
                where id=new.thread_id and business_id=new.business_id and state='open' and not urgent)
        then raise sqlstate 'PT409' using message='Automatic permission unavailable'; end if;
    end if;
    new.approval_id=gen_random_uuid();
    new.approval_digest=public.delivery_digest(new);
    new.container_id=null; new.dispatched_at=null; new.recovery_checks=0;
    new.recovery_at=null; new.reconciliation=null;
    return new;
end $$;
-- Run after the existing guard_calendar and link_inbox triggers.
create trigger profile_authorization before insert or update on public.marketing_jobs
    for each row when (new.kind in ('post','reply')) execute function public.guard_authorization();

create function public.audit_delivery() returns trigger language plpgsql security definer set search_path='' as $$
begin
    if tg_op='INSERT' or new.status<>old.status or new.approval_id is distinct from old.approval_id
        or new.delivery_id is distinct from old.delivery_id or new.correction is distinct from old.correction then
        insert into public.delivery_history(business_id,job_id,version,approval_id,approval_digest,
            actor,mode,status,risk,attempts,scheduled_at,external_id)
        values (new.business_id,new.id,new.version,new.approval_id,new.approval_digest,
            coalesce((new.correction->>'actor')::uuid,(new.reconciliation->>'actor')::uuid,new.approved_by),new.approval_mode,
            new.status,new.risk,new.delivery_attempts,new.scheduled_at,new.delivery_id);
    end if;
    return null;
end $$;
create trigger record_delivery after insert or update of status on public.marketing_jobs
    for each row when (new.kind in ('post','reply')) execute function public.audit_delivery();

-- Fence stale workers and duplicate callbacks immediately before calling the platform.
create function public.begin_dispatch(tenant uuid, job uuid, action uuid, attempt integer, container text)
returns public.marketing_jobs language plpgsql security definer set search_path='' as $$
declare item public.marketing_jobs;
begin
    update public.marketing_jobs j set dispatched_at=now(),container_id=container,updated_at=now()
    where j.business_id=tenant and j.id=job and j.status='sending' and j.approval_id=action
      and j.delivery_attempts=attempt and j.dispatched_at is null and j.delivery_id is null
      and j.scheduled_at<=now() and j.account_id is not null
      and j.approval_digest=public.delivery_digest(j)
      and exists(select 1 from public.business_members where business_id=tenant
                 and user_id=j.approved_by and role='owner')
      and exists(select 1 from public.brand_profiles where business_id=tenant
                 and revision=j.profile_revision and not coalesce((data->>'paused')::boolean,false)
                 and not coalesce((policy->>'paused')::boolean,false))
      and (j.kind='post' or exists(select 1 from public.customer_threads t
          where t.id=j.thread_id and t.business_id=tenant
          and (t.state='open' or (t.state='human' and j.input->>'manual_text' is not null))))
    returning * into item;
    if not found then raise sqlstate 'PT409' using message='Dispatch no longer authorized'; end if;
    return item;
end $$;
revoke execute on function public.begin_dispatch from public,anon,authenticated;
grant execute on function public.begin_dispatch to service_role;

-- DM retention also covers free-text correction and recovery notes.
create function public.expire_review_notes() returns trigger language plpgsql set search_path='' as $$
begin
    new.correction=null;
    new.reconciliation=null;
    return new;
end $$;
create trigger expire_notes before update of input on public.marketing_jobs
    for each row when (new.kind='reply' and new.input->>'expired'='true')
    execute function public.expire_review_notes();
revoke execute on function public.expire_review_notes from public,anon,authenticated;

-- Owner correction and requeue commit together. A concurrent brand edit wins.
create function public.correct_and_revise(tenant uuid, actor uuid, job uuid, expected uuid,
                                          fact_name text, fact_value text, payload jsonb)
returns public.marketing_jobs language plpgsql security definer set search_path='' as $$
declare prior public.marketing_jobs;
begin
    select * into prior from public.marketing_jobs
        where business_id=tenant and id=job and kind in ('reply','post') for update;
    if not found or not exists(select 1 from public.business_members
        where business_id=tenant and user_id=actor and role='owner') then
        raise sqlstate 'PT409' using message='Record unavailable';
    end if;
    update public.brand_profiles set data=jsonb_set(data,'{facts}',
        coalesce(data->'facts','{}'::jsonb)||jsonb_build_object(fact_name,fact_value)),
        revision=gen_random_uuid(),updated_at=now()
    where business_id=tenant and revision=expected;
    if not found then raise sqlstate 'PT409' using message='Stale brand'; end if;
    return public.enqueue_marketing(tenant,'correction:'||job::text,prior.kind,payload,job);
end $$;

do $$
declare t text;
begin
    foreach t in array array['policy_versions','delivery_history','owner_decisions'] loop
        execute format('alter table public.%I enable row level security',t);
        execute format('revoke all on public.%I from public,anon,authenticated,service_role',t);
        execute format('grant select on public.%I to service_role',t);
    end loop;
end $$;
grant insert,update on public.owner_decisions to service_role;
-- Record rejections as live session context without copying DM content.
create function public.session_rejection() returns trigger language plpgsql security definer set search_path='' as $$
declare s public.creative_sessions; prior public.marketing_jobs; note text; reviewer uuid;
begin
    if new.kind<>'post' or new.input->>'session_id' is null then return null; end if;
    if tg_op='INSERT' then
        if new.parent_id is null then return null; end if;
        select * into prior from public.marketing_jobs where business_id=new.business_id and id=new.parent_id;
        if prior.correction is not null then return null; end if;
        note=new.input->>'feedback'; reviewer=(new.input->>'reviewer')::uuid;
    else
        prior=new;
        note=new.correction->>'feedback'; reviewer=(new.correction->>'actor')::uuid;
    end if;
    if note is null or reviewer is null then return null; end if;
    select * into s from public.creative_sessions where business_id=new.business_id
        and id=(new.input->>'session_id')::uuid and thread_id is null for update;
    if found then
        insert into public.creative_feedback(business_id,session_id,revision,author,action,instruction,
            job_id,evidence_key,style) values (new.business_id,s.id,s.revision+1,reviewer,'reject',note,
            prior.id,coalesce((prior.input->>'root')::uuid,prior.id),coalesce(prior.input->>'style',''));
    end if;
    return null;
end $$;
create trigger rejected_direction after insert or update of correction on public.marketing_jobs
    for each row execute function public.session_rejection();
revoke execute on function public.session_rejection from public,anon,authenticated;

create trigger policy_hook after insert on public.policy_versions
    for each row execute function public.emit_workflow_event();
create trigger measurement_hook after insert or update on public.marketing_outcomes
    for each row execute function public.emit_workflow_event();
create trigger decision_hook after insert or update on public.owner_decisions
    for each row execute function public.emit_workflow_event();
create trigger decision_learning after update of status on public.owner_decisions
    for each row execute function public.request_learning();
revoke execute on function public.save_policy,public.correct_and_revise,public.delivery_digest,
    public.guard_authorization,public.audit_delivery,public.queue_outcome_review from public,anon,authenticated;
grant execute on function public.save_policy,public.correct_and_revise to service_role;

commit;
