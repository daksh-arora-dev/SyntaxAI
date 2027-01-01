-- Phase 1, after 20270101225000. Keep review work on the original tenant-scoped job.
begin;
alter table public.marketing_jobs
    add column case_assignee uuid references auth.users on delete set null,
    add column case_resolution text,
    add column case_resolved_by uuid references auth.users on delete set null,
    add column case_resolved_at timestamptz,
    add column failed_revisions integer not null default 0 check (failed_revisions between 0 and 3),
    add column revision_failed boolean not null default false;

create index feedback_inbox on public.marketing_jobs(business_id,case_assignee,updated_at desc)
    where kind='review_feedback' and status='escalated';

create function public.guard_feedback_case() returns trigger language plpgsql security definer set search_path='' as $$
begin
    if new.input ? 'expired' then
        new.case_assignee=null; new.case_resolution=null;
        new.case_resolved_by=null; new.case_resolved_at=null;
    elsif new.case_assignee is distinct from old.case_assignee or new.case_resolution is distinct from old.case_resolution then
        if old.status<>'escalated' or old.retain_until<=now()
           or (new.case_assignee is not null and not exists (
                select 1 from public.business_members where business_id=new.business_id and user_id=new.case_assignee))
           or (new.case_resolution is not null and (new.status<>'ready' or new.case_resolved_at is null
                or not exists(select 1 from public.business_members where business_id=new.business_id
                    and user_id=new.case_resolved_by and (role='owner' or user_id=old.case_assignee))))
        then raise sqlstate 'PT409' using message='Feedback changed or assignment unavailable'; end if;
    end if;
    return new;
end $$;
create trigger feedback_case before update of case_assignee,case_resolution,input on public.marketing_jobs
    for each row when (new.kind='review_feedback') execute function public.guard_feedback_case();

-- Count one failed generated child, even if it is rejected again. Infrastructure failures,
-- edits to a first draft, manual edits and successful revisions do not spend the allowance.
create function public.count_failed_revision() returns trigger language plpgsql set search_path='' as $$
begin
    if tg_op='INSERT' then
        select failed_revisions into strict new.failed_revisions from public.marketing_jobs
            where business_id=new.business_id and id=new.parent_id;
    elsif not old.revision_failed and new.input->>'manual_text' is null and new.input->>'selected_text' is null
        and (new.revision_failed or (new.correction is not null and new.correction is distinct from old.correction)) then
        new.revision_failed=true;
        new.failed_revisions=least(3,old.failed_revisions+1);
        if new.failed_revisions=3 then new.status='escalated'; new.risk='human'; end if;
    end if;
    return new;
end $$;
create trigger count_revision before insert or update of revision_failed,correction on public.marketing_jobs
    for each row when (new.parent_id is not null and new.kind in ('post','reply'))
    execute function public.count_failed_revision();

-- Allow editable Studio drafts, fence stale edits, and check limits under the parent lock.
create or replace function public.enqueue_marketing(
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
        if not found or not (prior.status in ('review','blocked','escalated','approved')
            or (task='post' and prior.status='ready'))
           or (payload->>'parent_updated_at' is not null
               and prior.updated_at is distinct from (payload->>'parent_updated_at')::timestamptz)
           or (prior.failed_revisions>=3 and nullif(payload->>'manual_text','') is null)
           or prior.retain_until<=now() or prior.input ? 'expired' then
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


-- Verify both revisions and update the source record in the same transaction as the child job.
create or replace function public.correct_and_revise(tenant uuid, actor uuid, job uuid, expected uuid,
                                          fact_name text, fact_value text, payload jsonb)
returns public.marketing_jobs language plpgsql security definer set search_path='' as $$
declare prior public.marketing_jobs; patch jsonb:=payload->'product_correction'; item public.products;
begin
    select * into prior from public.marketing_jobs
        where business_id=tenant and id=job and kind in ('reply','post') for update;
    if not found or not exists(select 1 from public.business_members
        where business_id=tenant and user_id=actor and role='owner') then
        raise sqlstate 'PT409' using message='Record unavailable';
    end if;
    if patch is not null then
        select * into item from public.products where business_id=tenant
            and id=(patch->>'product_id')::uuid and updated_at=(patch->>'updated_at')::timestamptz for update;
        if not found or fact_name is not null or fact_value is not null
            or not (patch ?| array['price','stock','valid_until'])
            or (patch ? 'price')<>(patch ? 'currency')
            or (patch ? 'currency' and patch->>'currency' !~ '^[A-Z]{3}$')
            or (jsonb_array_length(coalesce(nullif(prior.input->'product_ids','null'),'[]'))>0
                and not ((prior.input->'product_ids') ? item.id::text))
        then raise sqlstate 'PT409' using message='Stale or unrelated product'; end if;
        perform 1 from public.brand_profiles where business_id=tenant and revision=expected for update;
        if not found then raise sqlstate 'PT409' using message='Stale brand'; end if;
        -- Existing triggers invalidate old approvals and enqueue a catalog impact check.
        update public.products set price=coalesce((patch->>'price')::numeric,price),
            currency=coalesce(patch->>'currency',currency),stock=coalesce((patch->>'stock')::integer,stock),
            valid_until=coalesce((patch->>'valid_until')::timestamptz,valid_until),updated_at=clock_timestamp()
            where business_id=tenant and id=item.id;
        -- Only retain the lookup key. The worker always reads the live row.
        payload=jsonb_set(payload,'{product_correction}',jsonb_build_object('product_id',item.id));
    else
        if nullif(btrim(fact_name),'') is null or nullif(btrim(fact_value),'') is null then
            raise sqlstate 'PT409' using message='Missing fact'; end if;
        update public.brand_profiles set data=jsonb_set(data,'{facts}',
            coalesce(data->'facts','{}'::jsonb)||jsonb_build_object(fact_name,fact_value)),
            revision=gen_random_uuid(),updated_at=now()
            where business_id=tenant and revision=expected;
        if not found then raise sqlstate 'PT409' using message='Stale brand'; end if;
    end if;
    return public.enqueue_owner(tenant,actor,prior.kind,payload,'correction:'||job::text,job);
end $$;

-- One short-lived owner review covers the exact ordered file bytes and draft snapshot.
-- The API signs storage links separately. Never store a link in an approval.
create table public.media_reviews (
    id uuid primary key default gen_random_uuid(),
    business_id uuid not null references public.businesses on delete cascade,
    job_id uuid not null,
    actor uuid not null references auth.users,
    job_updated_at timestamptz not null,
    profile_revision uuid not null,
    binding text not null,
    files jsonb not null check (jsonb_typeof(files)='array' and jsonb_array_length(files) between 1 and 10),
    expires_at timestamptz not null default now()+interval '15 minutes',
    confirmed_at timestamptz,
    foreign key (business_id,job_id) references public.marketing_jobs(business_id,id) on delete cascade
);
alter table public.media_reviews enable row level security;
revoke all on public.media_reviews from public,anon,authenticated,service_role;
grant select,insert on public.media_reviews to service_role;
create index pending_media_reviews on public.media_reviews(expires_at) where confirmed_at is null;

create function public.require_media_review() returns trigger language plpgsql security definer set search_path='' as $$
declare proof jsonb:=new.result->'media_review'; receipt public.media_reviews;
begin
    if new.status not in ('approved','sending') or
       (new.input->>'asset_id' is null and new.result->'studio' is null and new.account_id is null
        and coalesce(new.result#>>'{concept,format}',new.input#>>'{planned_post,format}','text')
            not in ('carousel','image','video','reel')) then return new; end if;
    if tg_op='INSERT' or proof->>'id' is null then
        raise sqlstate 'PT409' using message='Review saved media before approval'; end if;
    select * into receipt from public.media_reviews where business_id=new.business_id and job_id=new.id
        and actor=new.approved_by and id=(proof->>'id')::uuid and profile_revision=new.profile_revision
        and files=proof->'files' and binding=proof->>'binding' for update;
    if not found or new.input->>'asset_id' is distinct from receipt.files#>>'{0,id}'
       or (new.account_id is not null and jsonb_array_length(receipt.files)<>1) then
        raise sqlstate 'PT409' using message='Unverified media'; end if;
    if old.status in ('approved','sending') then
        if receipt.confirmed_at is null or proof is distinct from old.result->'media_review' then
            raise sqlstate 'PT409' using message='Approved media changed'; end if;
    else
        if receipt.confirmed_at is not null or receipt.expires_at<=clock_timestamp()
           or receipt.job_updated_at<>old.updated_at then
            raise sqlstate 'PT409' using message='Stale or used review'; end if;
        update public.media_reviews set confirmed_at=clock_timestamp() where id=receipt.id;
    end if;
    return new;
end $$;
create trigger verify_review before insert or update of status,dispatched_at on public.marketing_jobs
    for each row when (new.kind='post') execute function public.require_media_review();

-- Never silently grandfather a media approval that predates the review receipt.
update public.marketing_jobs set status='blocked',approved_by=null,approved_at=null,account_id=null,
    reason='Review final media again after the approval update.',updated_at=now()
    where kind='post' and status='approved' and (input->>'asset_id' is not null or result ? 'studio'
        or account_id is not null or coalesce(result#>>'{concept,format}',input#>>'{planned_post,format}')
            in ('carousel','image','video','reel'));

alter function public.expire_marketing_data() rename to expire_before_media_reviews;
create function public.expire_marketing_data() returns void language plpgsql security definer set search_path='' as $$
begin
    perform public.expire_before_media_reviews();
    delete from public.media_reviews where expires_at<=now() and confirmed_at is null;
end $$;

revoke execute on function public.guard_feedback_case,public.count_failed_revision,public.require_media_review,
    public.expire_marketing_data,public.expire_before_media_reviews from public,anon,authenticated;
grant execute on function public.expire_marketing_data to service_role;
commit;
