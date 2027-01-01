-- Blocks 06–08. Apply after marketing_workflows. Existing jobs remain readable.
begin;

alter table public.brand_profiles add column remembered_styles jsonb not null default '{}';
alter table public.brand_profiles add column creative_rules jsonb not null default '{}';
alter table public.marketing_jobs add unique (business_id, id);
alter table public.marketing_jobs drop constraint marketing_jobs_kind_check;
alter table public.marketing_jobs add constraint marketing_jobs_kind_check
    check (kind in ('brand','campaign','post','reply','insights','image','video','index','rebalance'));

create table public.products (
    id uuid primary key default gen_random_uuid(),
    business_id uuid not null references public.businesses on delete cascade,
    name text not null,
    details text not null,
    price numeric(14,2) check (price >= 0),
    currency text,
    stock integer check (stock >= 0),
    asset_id uuid references public.marketing_assets on delete set null,
    valid_until timestamptz,
    updated_at timestamptz not null default now(),
    unique (business_id, name)
);

-- A change to verified facts or a mandatory rule invalidates outstanding approvals.
create function public.invalidate_product_drafts() returns trigger language plpgsql set search_path='' as $$
begin
    update public.brand_profiles set revision=gen_random_uuid(), updated_at=now()
      where business_id=coalesce(new.business_id,old.business_id);
    return null;
end $$;
create trigger product_changed after insert or update or delete on public.products
for each row execute function public.invalidate_product_drafts();

create table public.campaign_slots (
    id uuid primary key default gen_random_uuid(),
    business_id uuid not null references public.businesses on delete cascade,
    campaign_id uuid not null,
    position integer not null check (position >= 0),
    scheduled_at timestamptz not null,
    expires_at timestamptz,
    locked boolean not null default false,
    paused boolean not null default false,
    choice integer not null default 0 check (choice >= 0),
    updated_at timestamptz not null default now(),
    foreign key (business_id,campaign_id) references public.marketing_jobs(business_id,id) on delete cascade,
    unique (business_id,campaign_id,position),
    unique (business_id,campaign_id,scheduled_at) deferrable initially deferred,
    check (scheduled_at < expires_at)
);
create index campaign_calendar on public.campaign_slots (business_id,scheduled_at);

create function public.populate_campaign_slots() returns trigger language plpgsql set search_path='' as $$
begin
    insert into public.campaign_slots(business_id,campaign_id,position,scheduled_at,expires_at)
    select new.business_id,new.id,n-1,slot::timestamptz,(new.result->>'expires_at')::timestamptz
    from jsonb_array_elements_text(new.result->'suggested_times') with ordinality as s(slot,n)
    on conflict (business_id,campaign_id,position) do nothing;
    return null;
end $$;
create trigger create_calendar after update of status on public.marketing_jobs
for each row when (new.kind='campaign' and new.status='ready' and old.status<>'ready')
execute function public.populate_campaign_slots();

insert into public.campaign_slots(business_id,campaign_id,position,scheduled_at)
select j.business_id,j.id,n-1,slot::timestamptz
from public.marketing_jobs j cross join lateral
jsonb_array_elements_text(j.result->'suggested_times') with ordinality as s(slot,n)
where j.kind='campaign' and j.status='ready';

-- Preserve lifecycle and timestamps of previously generated campaign posts and revisions.
update public.marketing_jobs j
   set input=j.input || jsonb_build_object('slot_id',s.id,'choice',0)
  from public.campaign_slots s
  join public.marketing_jobs root on root.business_id=s.business_id and root.kind='post'
    and root.request_key='campaign:'||s.campaign_id::text||':'||s.position::text
 where j.business_id=s.business_id and j.kind='post'
   and (j.id=root.id or j.input->>'root'=root.id::text)
   and j.input->>'campaign_id'=s.campaign_id::text;

create table public.customer_threads (
    id uuid primary key default gen_random_uuid(),
    business_id uuid not null references public.businesses on delete cascade,
    thread_key text not null,
    channel text not null check (channel in ('dm','comment')),
    state text not null default 'open' check (state in ('open','human','resolved')),
    lead text not null default 'none' check (lead in ('none','new','qualified','won','lost')),
    urgent boolean not null default false,
    updated_at timestamptz not null default now(),
    unique (business_id,thread_key),
    unique (business_id,id)
);
alter table public.marketing_jobs add column thread_id uuid,
    add foreign key (business_id,thread_id) references public.customer_threads(business_id,id);
create index inbox_history on public.marketing_jobs(business_id,thread_id,created_at) where kind='reply';
create index inbox_activity on public.customer_threads(business_id,updated_at desc);

-- Link inbound events in the same transaction that deduplicates and enqueues them.
create function public.link_customer_thread() returns trigger language plpgsql set search_path='' as $$
begin
    if new.parent_id is not null then
        select thread_id into new.thread_id from public.marketing_jobs
         where business_id=new.business_id and id=new.parent_id;
    else
        insert into public.customer_threads(business_id,thread_key,channel)
        values (new.business_id,concat_ws(':',new.input->>'account_id',new.input->>'channel',
            coalesce(new.input->>'thread_root',new.input->>'target')),new.input->>'channel')
        on conflict (business_id,thread_key) do update set updated_at=now(),
            state=case when customer_threads.state='resolved' then 'open' else customer_threads.state end
        returning id into new.thread_id;
    end if;
    return new;
end $$;
create trigger link_inbox before insert on public.marketing_jobs
for each row when (new.kind='reply') execute function public.link_customer_thread();

insert into public.customer_threads(business_id,thread_key,channel,updated_at)
select business_id,concat_ws(':',input->>'account_id',input->>'channel',input->>'target'),
    input->>'channel',max(created_at)
from public.marketing_jobs where kind='reply' and input->>'channel' in ('dm','comment')
group by 1,2,3;
update public.marketing_jobs j set thread_id=t.id from public.customer_threads t
where j.kind='reply' and j.business_id=t.business_id
and t.thread_key=concat_ws(':',j.input->>'account_id',j.input->>'channel',j.input->>'target');

-- Do not silently reopen earlier unresolved escalations.
update public.customer_threads t set state='human'
where exists (select 1 from public.marketing_jobs j where j.thread_id=t.id and j.status='escalated');

create table public.creative_sessions (
    id uuid primary key default gen_random_uuid(),
    business_id uuid not null references public.businesses on delete cascade,
    title text not null,
    campaign_id uuid,
    thread_id uuid,
    revision integer not null default 0,
    updated_at timestamptz not null default now(),
    check (num_nonnulls(campaign_id,thread_id)<=1),
    unique (business_id,id),
    foreign key (business_id,campaign_id) references public.marketing_jobs(business_id,id) on delete cascade,
    foreign key (business_id,thread_id) references public.customer_threads(business_id,id) on delete cascade
);

create table public.creative_feedback (
    id uuid primary key default gen_random_uuid(),
    business_id uuid not null references public.businesses on delete cascade,
    session_id uuid not null,
    revision integer not null check (revision>0),
    author uuid references auth.users on delete set null,
    evidence_key uuid,
    action text not null check (action in ('instruct','edit','choose','reject','regenerate','approve',
        'remember','lock','unlock','forget','references')),
    instruction text not null default '',
    style text not null default '',
    refs uuid[],
    job_id uuid,
    project jsonb,
    expires_at timestamptz,
    created_at timestamptz not null default now(),
    unique (session_id,revision),
    foreign key (business_id,session_id) references public.creative_sessions(business_id,id) on delete cascade,
    foreign key (business_id,job_id) references public.marketing_jobs(business_id,id) on delete cascade
);
create index feedback_by_business on public.creative_feedback(business_id,created_at desc);
create index session_campaign on public.creative_sessions(business_id,campaign_id);
create index session_thread on public.creative_sessions(business_id,thread_id);

-- Append-only history. A stale revision cannot overwrite another browser's edits.
create function public.record_creative_feedback() returns trigger language plpgsql set search_path='' as $$
begin
    update public.creative_sessions set revision=new.revision, updated_at=now()
     where business_id=new.business_id and id=new.session_id and revision=new.revision-1;
    if not found then raise sqlstate 'PT409' using message='Stale session'; end if;
    if new.action in ('remember','forget') then
        update public.brand_profiles set remembered_styles=case when new.action='remember'
            then remembered_styles || jsonb_build_object(new.style,jsonb_build_object(
                'id',new.id,'instruction',new.instruction,'expires_at',new.expires_at))
            else remembered_styles - new.style end
          where business_id=new.business_id;
        if not found then raise sqlstate 'PT409' using message='Missing brand'; end if;
    end if;
    if new.action in ('lock','unlock') then
        update public.brand_profiles set revision=gen_random_uuid(), updated_at=now(),
          creative_rules=case when new.action='lock'
              then creative_rules || jsonb_build_object(new.style,new.instruction)
              else creative_rules - new.style end
         where business_id=new.business_id;
        if not found then raise sqlstate 'PT409' using message='Missing brand'; end if;
    end if;
    return new;
end $$;
create trigger append_feedback before insert on public.creative_feedback
for each row execute function public.record_creative_feedback();

-- A takeover revokes outstanding automated authorizations, including on later reopening.
create function public.stop_thread_delivery() returns trigger language plpgsql set search_path='' as $$
begin
    update public.marketing_jobs set status='escalated',reason='Thread handed to owner or resolved',
        approved_at=null,approved_by=null,account_id=null,updated_at=now()
    where business_id=new.business_id and thread_id=new.id and status in ('review','approved')
        and (new.state='resolved' or input->>'manual_text' is null);
    return null;
end $$;
create trigger revoke_thread_replies after update of state on public.customer_threads
for each row when (new.state<>old.state and new.state<>'open')
execute function public.stop_thread_delivery();

-- Remove DM thread metadata and session copies after the final retained message expires.
create function public.cleanup_private_thread() returns trigger language plpgsql set search_path='' as $$
begin
    delete from public.customer_threads t where t.id=old.thread_id and t.channel='dm'
        and not exists (select 1 from public.marketing_jobs j where j.thread_id=t.id);
    return null;
end $$;
create function public.unlink_private_thread() returns trigger language plpgsql set search_path='' as $$
begin
    new.thread_id=null;
    return new;
end $$;
create trigger unlink_expired before update of input on public.marketing_jobs
for each row when (old.thread_id is not null and new.input->>'expired'='true')
execute function public.unlink_private_thread();
create trigger clean_expired after update on public.marketing_jobs
for each row when (old.thread_id is not null and new.thread_id is null)
execute function public.cleanup_private_thread();

-- Move an existing draft with its slot. Never silently move an approved publication.
create function public.update_campaign_slot() returns trigger language plpgsql set search_path='' as $$
declare draft public.marketing_jobs;
begin
    if old.locked and (new.scheduled_at<>old.scheduled_at or new.choice<>old.choice) then
        raise sqlstate 'PT409' using message='Unlock the slot first';
    end if;
    if new.scheduled_at<>old.scheduled_at and new.scheduled_at<=now() then
        raise sqlstate 'PT409' using message='Choose a future time';
    end if;
    select * into draft from public.marketing_jobs
        where business_id=new.business_id and kind='post' and input->>'slot_id'=new.id::text
        and status not in ('rejected','cancelled') order by version desc limit 1 for update;
    if found then
        if new.choice<>old.choice or draft.status in ('sending','sent','uncertain') then
            raise sqlstate 'PT409' using message='Draft already generated or sending';
        end if;
        if new.scheduled_at<>old.scheduled_at or (new.paused and not old.paused) then
            update public.marketing_jobs set scheduled_at=new.scheduled_at, updated_at=now(),
                status=case when status='approved' then 'review' else status end,
                approved_at=null,approved_by=null,account_id=null
            where id=draft.id and status not in ('queued','running');
        end if;
    end if;
    if new.scheduled_at<>old.scheduled_at and draft.id is null then
        update public.marketing_jobs set result=result-'drafts_queued',updated_at=now()
          where business_id=new.business_id and id=new.campaign_id and result ? 'drafts_queued';
    end if;
    new.updated_at=clock_timestamp();
    return new;
end $$;
create trigger edit_slot before update on public.campaign_slots
for each row execute function public.update_campaign_slot();
create index draft_slot on public.marketing_jobs (business_id,(input->>'slot_id')) where kind='post';

create function public.check_draft_slot() returns trigger language plpgsql set search_path='' as $$
declare slot public.campaign_slots;
begin
    select * into slot from public.campaign_slots where business_id=new.business_id
        and id=(new.input->>'slot_id')::uuid for share;
    if not found or slot.campaign_id::text is distinct from new.input->>'campaign_id' then
        raise sqlstate 'PT409' using message='Unknown campaign slot';
    end if;
    if tg_op='INSERT' and new.parent_id is null and
        (slot.scheduled_at<=now() or slot.paused or slot.choice is distinct from (new.input->>'choice')::integer) then
        raise sqlstate 'PT409' using message='Slot changed while drafting';
    end if;
    if new.status='approved' and (slot.paused or new.scheduled_at is distinct from slot.scheduled_at
        or slot.expires_at<=greatest(now(),new.scheduled_at)) then
        raise sqlstate 'PT409' using message='Slot unavailable';
    end if;
    if new.status in ('review','ready','blocked','escalated') and pg_trigger_depth()=1 then
        new.scheduled_at=slot.scheduled_at;
    end if;
    return new;
end $$;
create trigger guard_calendar before insert or update of status on public.marketing_jobs
for each row when (new.kind='post' and new.input->>'slot_id' is not null)
execute function public.check_draft_slot();

-- Atomic compare-and-swap for the proposed calendar. A concurrent owner edit wins.
create function public.rebalance_calendar(tenant uuid, campaign uuid, changes jsonb)
returns integer language plpgsql set search_path='' as $$
declare item record; moved integer := 0;
begin
    perform 1 from public.campaign_slots where business_id=tenant and campaign_id=campaign
        order by id for update;
    if (select count(*) from public.campaign_slots where business_id=tenant and campaign_id=campaign)
       <>jsonb_array_length(changes) then
        raise sqlstate 'PT409' using message='Calendar changed';
    end if;
    for item in select * from jsonb_to_recordset(changes) as c(id uuid,updated_at timestamptz,at_time timestamptz)
    loop
        if not exists (select 1 from public.campaign_slots where business_id=tenant and campaign_id=campaign
                and id=item.id and updated_at=item.updated_at) then
            raise sqlstate 'PT409' using message='Calendar changed';
        end if;
        if item.at_time is not null then
            if exists (select 1 from public.marketing_jobs where business_id=tenant
                    and kind='post' and input->>'slot_id'=item.id::text) then
                raise sqlstate 'PT409' using message='Already drafted';
            end if;
            update public.campaign_slots set scheduled_at=item.at_time
              where business_id=tenant and id=item.id and not paused and not locked;
            if not found then raise sqlstate 'PT409' using message='Slot locked'; end if;
            moved=moved+1;
        end if;
    end loop;
    return moved;
end $$;
revoke execute on function public.rebalance_calendar from public,anon,authenticated;
grant execute on function public.rebalance_calendar to service_role;

-- A pull-based integration feed. Consumers fetch details via the owner APIs.
create table public.workflow_events (
    id bigint generated always as identity primary key,
    business_id uuid not null references public.businesses on delete cascade,
    resource text not null,
    resource_id uuid not null,
    operation text not null,
    status text,
    created_at timestamptz not null default now()
);
create index events_cursor on public.workflow_events(business_id,id);
create function public.emit_workflow_event() returns trigger language plpgsql security definer set search_path='' as $$
declare item jsonb := case when tg_op='DELETE' then to_jsonb(old) else to_jsonb(new) end;
begin
    if exists(select 1 from public.businesses where id=(item->>'business_id')::uuid) then
        perform pg_advisory_xact_lock(hashtextextended('events:'||(item->>'business_id'),0));
        insert into public.workflow_events(business_id,resource,resource_id,operation,status)
        values ((item->>'business_id')::uuid,tg_table_name,(item->>'id')::uuid,lower(tg_op),
                coalesce(item->>'status',item->>'state',item->>'action'));
    end if;
    return null;
end $$;

do $$
declare t text;
begin
    foreach t in array array['products','creative_sessions','creative_feedback','customer_threads',
                             'campaign_slots','workflow_events'] loop
        execute format('alter table public.%I enable row level security',t);
        execute format('revoke all on public.%I from public,anon,authenticated',t);
        execute format('grant select on public.%I to service_role',t);
        if t<>'workflow_events' then
            execute format('grant insert,update,delete on public.%I to service_role',t);
        end if;
    end loop;
    foreach t in array array['products','creative_sessions','creative_feedback','customer_threads',
                             'campaign_slots','marketing_jobs'] loop
        execute format('create trigger workflow_event after insert or update or delete on public.%I
            for each row execute function public.emit_workflow_event()',t);
    end loop;
end $$;
revoke insert,update,delete on public.workflow_events from service_role;
revoke update,delete on public.creative_feedback from service_role;
revoke execute on function public.invalidate_product_drafts,public.populate_campaign_slots,
    public.link_customer_thread,public.record_creative_feedback,public.cleanup_private_thread,
    public.unlink_private_thread,public.update_campaign_slot,public.check_draft_slot,
    public.stop_thread_delivery,public.emit_workflow_event from public,anon,authenticated;
commit;
