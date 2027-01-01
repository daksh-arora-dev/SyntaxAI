-- Block 17. Append-only controls, redacted execution history and owner evaluations.
begin;
create table public.workflow_controls (
    id uuid primary key default gen_random_uuid(),
    business_id uuid not null references public.businesses on delete cascade,
    task text not null,
    revision integer not null,
    paused boolean not null,
    limits jsonb not null default '{}',
    reason text not null,
    actor uuid references auth.users on delete set null,
    automatic boolean not null default false,
    created_at timestamptz not null default now(),
    unique(business_id,task,revision)
);

create table public.workflow_runs (
    id uuid primary key default gen_random_uuid(),
    business_id uuid not null references public.businesses on delete cascade,
    job_id uuid,
    task text not null,
    control_revision integer not null,
    profile_revision uuid,
    workflow_version text not null,
    status text not null,
    attempt integer,
    duration_ms bigint not null,
    queue_ms bigint,
    calls jsonb not null default '[]',
    tokens bigint not null default 0,
    estimated_inr numeric,
    intent text,
    created_at timestamptz not null default now(),
    unique(business_id,id),
    foreign key (business_id,job_id) references public.marketing_jobs(business_id,id) on delete cascade
);
create index workflow_usage on public.workflow_runs(business_id,task,created_at desc);
create index workflow_by_job on public.workflow_runs(business_id,job_id);

create table public.workflow_reviews (
    id uuid primary key default gen_random_uuid(),
    business_id uuid not null references public.businesses on delete cascade,
    run_id uuid unique not null,
    task text not null,
    brand_fit boolean,
    facts_correct boolean,
    reply_correct boolean,
    expected_intent text,
    should_escalate boolean,
    intent_correct boolean,
    escalated boolean,
    passed boolean not null,
    actor uuid references auth.users on delete set null,
    created_at timestamptz not null default now(),
    foreign key (business_id,run_id) references public.workflow_runs(business_id,id) on delete cascade
);
create index workflow_quality on public.workflow_reviews(business_id,task,created_at desc);

create function public.current_control(tenant uuid, workflow text)
returns public.workflow_controls language sql stable set search_path='' as $$
    select * from public.workflow_controls where business_id=tenant and task=workflow
    order by revision desc limit 1;
$$;

create function public.check_control() returns trigger language plpgsql security definer set search_path='' as $$
declare prior public.workflow_controls;
begin
    perform pg_advisory_xact_lock(hashtextextended(new.business_id::text||new.task,17));
    prior=public.current_control(new.business_id,new.task);
    if new.revision<>coalesce(prior.revision,0)+1 or
       (not new.automatic and not exists(select 1 from public.business_members
          where business_id=new.business_id and role='owner' and user_id=new.actor)) then
        raise sqlstate 'PT409' using message='Control revision or permissions changed';
    end if;
    return new;
end $$;
create trigger control_revision before insert on public.workflow_controls
    for each row execute function public.check_control();

create function public.enforce_limits() returns trigger language plpgsql security definer set search_path='' as $$
declare
    active public.workflow_controls; rule jsonb; since_time timestamptz;
    failures int; spending numeric; tokens_used bigint; quality numeric; samples int; issue text;
begin
    perform pg_advisory_xact_lock(hashtextextended(new.business_id::text||new.task,17));
    active=public.current_control(new.business_id,new.task);
    if active.id is null or active.paused then return null; end if;
    rule=active.limits;
    since_time=greatest(active.created_at,now()-interval '24 hours');
    select count(*) filter(where status in ('failed','uncertain')),sum(estimated_inr),sum(tokens)
      into failures,spending,tokens_used from public.workflow_runs
      where business_id=new.business_id and task=new.task and created_at>=since_time;
    select count(*),avg(r.passed::int) into samples,quality from public.workflow_reviews r
      join public.workflow_runs w on w.id=r.run_id
      where r.business_id=new.business_id and r.task=new.task and r.created_at>=since_time
        and w.control_revision=active.revision;
    if failures>=(rule->>'max_failures')::int then issue='Failure limit reached';
    elsif tokens_used>=(rule->>'max_tokens')::bigint then issue='Token limit reached';
    elsif spending>=(rule->>'max_inr')::numeric then issue='Estimated cost limit reached';
    elsif samples>=coalesce((rule->>'min_reviews')::int,5) and quality<(rule->>'min_pass_rate')::numeric
        then issue='Quality below minimum';
    elsif coalesce((rule->>'stop_on_missed_escalation')::boolean,false) and exists (
        select 1 from public.workflow_reviews r join public.workflow_runs w on w.id=r.run_id
        where r.business_id=new.business_id and r.task=new.task and r.created_at>=since_time
        and w.control_revision=active.revision and r.should_escalate and not r.escalated)
        then issue='Missed escalation';
    end if;
    if issue is not null then
        insert into public.workflow_controls(business_id,task,revision,paused,limits,reason,automatic)
        values(new.business_id,new.task,active.revision+1,true,rule,issue,true);
    end if;
    return null;
end $$;
create trigger monitor_run after insert on public.workflow_runs
    for each row execute function public.enforce_limits();
create trigger monitor_review after insert on public.workflow_reviews
    for each row execute function public.enforce_limits();

-- Record each delivery attempt exactly once on leaving the sending state.
create function public.delivery_run() returns trigger language plpgsql security definer set search_path='' as $$
begin
    insert into public.workflow_runs(business_id,task,job_id,control_revision,profile_revision,
        workflow_version,status,attempt,duration_ms,estimated_inr)
    values(new.business_id,'delivery',new.id,coalesce((public.current_control(new.business_id,'delivery')).revision,0),
        new.profile_revision,'2027.01.01.1',case when new.status='approved' then 'retry' else new.status end,
        new.delivery_attempts,greatest(0,extract(epoch from (clock_timestamp()-old.updated_at))*1000)::bigint,0);
    return null;
end $$;
create trigger track_delivery after update of status on public.marketing_jobs
    for each row when (old.status='sending' and new.status<>'sending') execute function public.delivery_run();

-- Recheck at the point of external side effect, including customer opt-outs during a send.
create function public.guard_dispatch() returns trigger language plpgsql security definer set search_path='' as $$
begin
    if (public.current_control(new.business_id,new.kind)).paused
       or (public.current_control(new.business_id,'delivery')).paused
       or new.retain_until<=now() or exists (
        select 1 from public.customer_permissions c where c.business_id=new.business_id
        and c.participant::text=new.input->>'participant' and not c.contact)
    then raise sqlstate 'PT409' using message='Dispatch paused or contact revoked'; end if;
    return new;
end $$;
create trigger dispatch_permission before update of dispatched_at on public.marketing_jobs
    for each row when (new.dispatched_at is not null and old.dispatched_at is null)
    execute function public.guard_dispatch();

-- Skip paused deliveries without consuming attempts or blocking the rest of the queue.
create or replace function public.claim_delivery() returns jsonb language plpgsql set search_path = '' as $$
declare item public.marketing_jobs;
begin
    update public.marketing_jobs set status='uncertain',reason='Check Instagram before retrying',
        updated_at=now() where status='sending' and updated_at<now()-interval '15 minutes';
    select * into item from public.marketing_jobs
    where status='approved' and account_id is not null and scheduled_at<=now()
        and not coalesce((public.current_control(business_id,kind)).paused,false)
        and not coalesce((public.current_control(business_id,'delivery')).paused,false)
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


create function public.monitoring_report(tenant uuid, days integer)
returns jsonb language sql stable set search_path='' as $$
with period as (select now()-make_interval(days=>days) as start_time),
runs as (select * from public.workflow_runs where business_id=tenant and created_at>=(select start_time from period)),
reviews as (select * from public.workflow_reviews where business_id=tenant and created_at>=(select start_time from period)),
jobs as (select * from public.marketing_jobs where business_id=tenant),
totals as (
    select count(*) as runs,count(*) filter(where status='failed') as failures,
        count(*) filter(where status='uncertain') as uncertain,
        round(avg(queue_ms)) as average_queue_ms,round(avg(duration_ms)) as average_runtime_ms,
        coalesce(sum(tokens),0) as tokens,count(*) filter(where estimated_inr is null) as unpriced_runs,
        sum(estimated_inr) as priced_subtotal_inr,
        case when count(estimated_inr)=count(*) then sum(estimated_inr) end as estimated_inr
    from runs
), results as (
    select (select count(distinct h.job_id) from public.delivery_history h join jobs j on j.id=h.job_id
            where j.kind='post' and h.status='approved' and h.created_at>=(select start_time from period)) as approved_posts,
           (select coalesce(sum(value),0) from public.marketing_outcomes where business_id=tenant and metric='resolved'
            and observed_at between (select start_time from period) and now()) as resolved_cases
)
select jsonb_build_object(
    'days',days,'usage',to_jsonb(totals),'results',to_jsonb(results),
    'inr_per_approved_post',estimated_inr/nullif(approved_posts,0),
    'inr_per_resolved_case',estimated_inr/nullif(resolved_cases,0),
    'quality',(select jsonb_build_object('reviews',count(*),'pass_rate',avg(passed::int),
        'brand_fit',avg(brand_fit::int),'facts_correct',avg(facts_correct::int),
        'reply_accuracy',avg(reply_correct::int),'intent_accuracy',avg(intent_correct::int),
        'escalation_recall',avg(escalated::int) filter(where should_escalate)) from reviews),
    'operations',(select jsonb_build_object(
        'failed_revisions',count(*) filter(where parent_id is not null and status='failed' and updated_at>=(select start_time from period)),
        'overdue_posts',count(*) filter(where kind='post' and status='approved' and account_id is not null and scheduled_at<now()),
        'unresolved_sends',count(*) filter(where status='uncertain'),
        'reconciled',count(*) filter(where reconciliation is not null and status in ('sent','failed') and updated_at>=(select start_time from period)),
        'repeated_delivery_ids',count(delivery_id)-count(distinct (account_id,delivery_id)) filter(where delivery_id is not null),
        'quarantined',count(*) filter(where status='quarantined' and created_at>=(select start_time from period)),
        'retention_overdue',count(*) filter(where retain_until<=now() and not (input ? 'expired'))) from jobs),
    'storage',(select jsonb_build_object('known_bytes',coalesce(sum(size_bytes),0),'unknown_sizes',count(*) filter(where size_bytes is null),
        'videos',count(*) filter(where mime='video/mp4'),'images',count(*) filter(where mime like 'image/%'))
        from public.marketing_assets where business_id=tenant),
    'memory',(select jsonb_build_object('retired_patterns',count(*) filter(where retired),
        'active_patterns',count(*) filter(where not retired and deleted_at is null and (expires_at is null or expires_at>now())))
        from public.brand_memory where business_id=tenant and source='learned'),
    'controls',coalesce((select jsonb_agg(to_jsonb(x)) from (
        select distinct on (task) * from public.workflow_controls where business_id=tenant order by task,revision desc
    ) x),'[]'::jsonb)
) from totals,results;
$$;

do $$
declare t text;
begin
    foreach t in array array['workflow_controls','workflow_runs','workflow_reviews'] loop
        execute format('alter table public.%I enable row level security',t);
        execute format('revoke all on public.%I from public,anon,authenticated,service_role',t);
        execute format('grant select,insert on public.%I to service_role',t);
    end loop;
end $$;
create trigger control_alert after insert on public.workflow_controls
    for each row execute function public.emit_workflow_event();
create trigger evaluation_event after insert on public.workflow_reviews
    for each row execute function public.emit_workflow_event();
revoke execute on function public.current_control,public.enforce_limits,public.guard_dispatch,
    public.check_control,public.delivery_run,public.monitoring_report from public,anon,authenticated;
grant execute on function public.current_control,public.monitoring_report to service_role;
commit;
