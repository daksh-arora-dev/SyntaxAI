begin;
create or replace function public.delivery_run() returns trigger language plpgsql security definer set search_path='' as $$
begin
    insert into public.workflow_runs(business_id,task,job_id,control_revision,profile_revision,
        workflow_version,status,attempt,duration_ms,estimated_inr)
    values(new.business_id,'delivery',new.id,coalesce((public.current_control(new.business_id,'delivery')).revision,0),
        new.profile_revision,'2027.01.02.2',case when new.status='approved' then 'retry' else new.status end,
        new.delivery_attempts,greatest(0,extract(epoch from (clock_timestamp()-old.updated_at))*1000)::bigint,0);
    return null;
end $$;

alter table public.marketing_assets add column speech_embedding extensions.vector(768);
-- Only selected examples enter generation. An explicit owner search can see all business media.
create function public.search_media(tenant uuid, reference_id uuid, query_vector extensions.vector,
                                   phrase text, selected_only boolean)
returns jsonb language sql stable set search_path=public,extensions as $$
with examples as (
    select distinct on (asset) asset,caption,id from public.brand_examples e
    cross join lateral unnest(e.asset_ids) asset where business_id=tenant and selected
    order by asset,created_at desc
), matches as (
    select a.id,a.label,a.mime,e.caption,e.id as example_id,
        greatest(case when ref.visual is not null and a.visual is not null
             then 1-(a.visual <=> ref.visual) end,
             case when query_vector is not null and a.speech_embedding is not null
             then 1-(a.speech_embedding <=> query_vector) end,
             ts_rank(to_tsvector('simple',a.label||' '||coalesce(e.caption,'')),
                     plainto_tsquery('simple',phrase))) as score
    from public.marketing_assets a left join examples e on e.asset=a.id
    left join public.marketing_assets ref on ref.business_id=tenant and ref.id=reference_id
    where a.business_id=tenant and a.id is distinct from reference_id
       and (not selected_only or e.id is not null)
       and a.mime in ('image/jpeg','image/png','video/mp4')
)
select coalesce(jsonb_agg(to_jsonb(r)),'[]') from (
    select * from matches where score>0 order by score desc,id limit 12) r;
$$;
revoke execute on function public.search_media from public,anon,authenticated;
grant execute on function public.search_media to service_role;

-- Evaluate reviewed runs by exact model, prompt and workflow configuration.
create view public.release_quality with (security_invoker=true) as
select r.business_id,r.task,r.workflow_version,r.control_revision,
    c.value->>'model' model,c.value->>'prompt_version' prompt_version,
    count(distinct r.id) runs,count(distinct v.run_id) reviewed,
    count(distinct v.run_id) filter(where v.passed) passed,
    count(distinct v.run_id) filter(where v.should_escalate and not v.escalated) missed_escalations,
    max(r.created_at) last_seen
from public.workflow_runs r left join public.workflow_reviews v on v.run_id=r.id and v.business_id=r.business_id
left join lateral jsonb_array_elements(r.calls) c on true
group by 1,2,3,4,5,6;

create table public.learning_changes (
    id uuid primary key default gen_random_uuid(),business_id uuid not null references public.businesses on delete cascade,
    recorded_at timestamptz not null default now(), added int not null, removed int not null,
    reversed int not null, mean_confidence_change numeric
);
create index learning_history on public.learning_changes(business_id,recorded_at desc);
create function public.track_learning() returns trigger language plpgsql security definer set search_path='' as $$
begin
    insert into public.learning_changes(business_id,added,removed,reversed,mean_confidence_change)
    with prior as (select x->>'key' k,x from jsonb_array_elements(old.report->'patterns') x where x->>'state'='verified'),
    latest as (select x->>'key' k,x from jsonb_array_elements(new.report->'patterns') x where x->>'state'='verified')
    select new.business_id,count(*) filter(where p.k is null),count(*) filter(where l.k is null),
        count(*) filter(where p.x->>'counterexample'<>l.x->>'counterexample'),
        avg(abs((p.x->>'confidence')::numeric-(l.x->>'confidence')::numeric))
    from prior p full join latest l using(k);
    return null;
end $$;
create trigger learning_changes after update of report on public.learning_state
    for each row execute function public.track_learning();

create table public.operational_alerts(
    id uuid primary key default gen_random_uuid(), business_id uuid not null references public.businesses on delete cascade,
    resource_id uuid not null, event text not null, created_at timestamptz not null default now(),
    attempts int not null default 0, next_try timestamptz not null default now(), delivered_at timestamptz
);
create index operational_alerts_due on public.operational_alerts(next_try) where delivered_at is null and attempts<5;
create function public.raise_workflow_alert() returns trigger language plpgsql security definer set search_path='' as $$
begin
    insert into public.operational_alerts(business_id,resource_id,event)
    values(new.business_id,new.id,case when tg_table_name='workflow_controls' then 'paused'
        else to_jsonb(new)->>'status' end);
    return null;
end $$;
create trigger operation_failed after update of status on public.marketing_jobs
    for each row when(new.status<>old.status and new.status in ('failed','uncertain','escalated'))
    execute function public.raise_workflow_alert();
create trigger automatic_pause after insert on public.workflow_controls
    for each row when(new.automatic and new.paused) execute function public.raise_workflow_alert();

create table public.access_audit(
    id uuid primary key default gen_random_uuid(), business_id uuid not null references public.businesses on delete cascade,
    actor uuid references auth.users on delete set null, operation text not null, resource text not null,
    status int not null,created_at timestamptz not null default now()
);
create index recent_access on public.access_audit(business_id,created_at desc);
alter table public.learning_changes enable row level security;
alter table public.operational_alerts enable row level security;
alter table public.access_audit enable row level security;
revoke all on public.learning_changes,public.operational_alerts,public.release_quality,public.access_audit
    from public,anon,authenticated,service_role;
grant select on public.learning_changes,public.operational_alerts,public.release_quality,public.access_audit to service_role;
grant insert on public.access_audit to service_role;
grant update(attempts,next_try,delivered_at) on public.operational_alerts to service_role;
alter function public.expire_marketing_data() rename to expire_before_audit;
create function public.expire_marketing_data() returns void language plpgsql security definer set search_path='' as $$
begin
    perform public.expire_before_audit();
    delete from public.learning_changes where recorded_at<now()-interval '180 days';
    delete from public.access_audit where created_at<now()-interval '90 days';
    delete from public.operational_alerts where created_at<now()-interval '90 days';
end $$;
revoke execute on function public.expire_before_audit,public.expire_marketing_data,public.track_learning,
    public.raise_workflow_alert from public,anon,authenticated;
grant execute on function public.expire_marketing_data to service_role;
create function public.reindex_library(tenant uuid,actor uuid,page_start integer)
returns jsonb language plpgsql security definer set search_path='' as $$
declare rec record; n integer=0; batch uuid=gen_random_uuid();
begin
    if not exists(select from public.business_members where business_id=tenant and user_id=actor and role='owner')
       or page_start<0 then raise sqlstate 'PT409' using message='Owner required'; end if;
    for rec in select * from (
        select id,created_at,jsonb_build_object('asset_id',id) payload from public.marketing_assets
            where business_id=tenant and mime in ('image/jpeg','image/png','video/mp4')
        union all
        select id,created_at,jsonb_build_object('memory_id',id,'revision',revision) from public.brand_memory
            where business_id=tenant and deleted_at is null and not retired and (expires_at is null or expires_at>now())
    ) items order by created_at,id limit 50 offset page_start loop
        perform public.enqueue_owner(tenant,actor,'index',rec.payload,'reindex:'||batch||':'||rec.id);
        n=n+1;
    end loop;
    return jsonb_build_object('queued',n,'next_offset',case when n=50 then page_start+n end);
end $$;
revoke execute on function public.reindex_library from public,anon,authenticated;
grant execute on function public.reindex_library to service_role;
commit;
