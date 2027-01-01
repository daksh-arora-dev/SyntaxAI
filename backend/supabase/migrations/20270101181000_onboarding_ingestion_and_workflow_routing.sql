-- Blocks 01–05. Apply after 20270101174000_review_policy_delivery_and_outcomes.sql.
begin;

alter table public.marketing_assets add column size_bytes bigint check(size_bytes>=0);
alter table public.marketing_assets add constraint tenant_asset_path check (
    path in (business_id||'/'||id||'.jpg',business_id||'/'||id||'.png',business_id||'/'||id||'.mp4',
             business_id||'/'||id||'.pdf',business_id||'/'||id||'.txt')) not valid;

create table public.brand_examples (
    id uuid primary key default gen_random_uuid(),
    business_id uuid not null references public.businesses on delete cascade,
    source text not null check (source in ('owner','instagram')),
    external_id text not null,
    caption text not null default '',
    published_at timestamptz,
    metrics jsonb not null default '{}',
    asset_ids uuid[] not null default '{}',
    selected boolean not null default true,
    created_at timestamptz not null default now(),
    unique (business_id,source,external_id)
);
create index brand_examples_recent on public.brand_examples(business_id,created_at desc);

create table public.brand_direction (
    business_id uuid primary key references public.businesses on delete cascade,
    job_id uuid not null,
    data jsonb not null,
    author uuid references auth.users on delete set null,
    updated_at timestamptz not null default now(),
    foreign key (business_id,job_id) references public.marketing_jobs(business_id,id)
);
alter table public.brand_profiles add column direction jsonb not null default '{}';

create function public.check_example_assets() returns trigger language plpgsql set search_path='' as $$
begin
    if cardinality(new.asset_ids)>20 or exists(
        select 1 from unnest(new.asset_ids) as ref where not exists(
            select 1 from public.marketing_assets where id=ref and business_id=new.business_id))
    then raise sqlstate 'PT409' using message='Invalid example assets'; end if;
    return new;
end $$;
create trigger example_assets before insert or update on public.brand_examples
    for each row execute function public.check_example_assets();

-- A direction may be selected before the owner has written the brand profile.
create function public.apply_direction() returns trigger language plpgsql security definer set search_path='' as $$
begin
    if tg_table_name='brand_profiles' then
        new.direction=coalesce((select data from public.brand_direction where business_id=new.business_id),'{}');
        return new;
    end if;
    update public.brand_profiles set direction=new.data,revision=gen_random_uuid(),updated_at=now()
      where business_id=new.business_id;
    return null;
end $$;
create trigger initial_direction before insert on public.brand_profiles
    for each row execute function public.apply_direction();
create trigger selected_direction after insert or update on public.brand_direction
    for each row execute function public.apply_direction();

create table public.intake_settings (
    business_id uuid primary key references public.businesses on delete cascade,
    comments boolean not null default true,
    direct_messages boolean not null default true,
    learn_comments boolean not null default true,
    learn_private boolean not null default false,
    private_days integer not null default 30 check (private_days between 1 and 365),
    messages_per_minute int not null default 15 check (messages_per_minute between 1 and 120)
);
create table public.customer_permissions (
    business_id uuid not null references public.businesses on delete cascade,
    participant uuid not null,
    contact boolean not null,
    learning boolean not null,
    updated_at timestamptz not null default now(),
    primary key (business_id,participant)
);

alter table public.marketing_jobs drop constraint marketing_jobs_kind_check;
alter table public.marketing_jobs add constraint marketing_jobs_kind_check check
    (kind in ('brand','campaign','post','reply','insights','image','video','index','rebalance',
              'directions','review_feedback','catalog_change','performance'));
alter table public.marketing_jobs
    add column event_type text not null default 'owner' check
        (event_type in ('customer','business','owner','schedule','performance')),
    add column event_source text not null default 'owner',
    add column occurred_at timestamptz not null default now(),
    add column requested_by uuid references auth.users on delete set null,
    add column retain_until timestamptz,
    add column learnable boolean not null default true;

update public.marketing_jobs set occurred_at=created_at,
    event_type=case when kind='reply' and version=1 then 'customer'
                    when input ? 'studio_schedule' then 'schedule' else 'owner' end,
    event_source=case when kind='reply' and version=1 then 'instagram'
                      when input ? 'studio_schedule' then 'calendar' else 'owner' end,
    learnable=coalesce(input->>'channel','')<>'dm',
    retain_until=case when input->>'channel'='dm' then
        coalesce((input->>'received_at')::timestamptz, created_at) + interval '30 days' end;
create index intake_lookup on public.marketing_jobs(business_id,event_type,created_at desc);
create index intake_sender on public.marketing_jobs(business_id,(input->>'participant'),created_at desc)
    where kind in ('reply','review_feedback');
create index retention_deadline on public.marketing_jobs(retain_until) where retain_until is not null;

-- Keep repeat DM conversations linked without storing sender IDs in permanent thread keys.
create function public.private_thread_key() returns trigger language plpgsql set search_path='' as $$
begin
    new.thread_key=encode(sha256(convert_to(new.business_id::text||':'||new.thread_key,'UTF8')),'hex');
    return new;
end $$;
update public.customer_threads
   set thread_key=encode(sha256(convert_to(business_id::text||':'||thread_key,'UTF8')),'hex')
 where channel='dm';
create trigger mask_dm_key before insert on public.customer_threads
    for each row when (new.channel='dm') execute function public.private_thread_key();
revoke execute on function public.private_thread_key from public,anon,authenticated;

-- Quarantined records cannot open or reactivate an inbox thread.
drop trigger link_inbox on public.marketing_jobs;
create trigger link_inbox before insert on public.marketing_jobs
    for each row when (new.kind='reply' and new.status<>'quarantined')
    execute function public.link_customer_thread();

create function public.event_origin() returns trigger language plpgsql set search_path='' as $$
declare prior public.marketing_jobs;
begin
    if new.parent_id is not null then
        select * into prior from public.marketing_jobs where business_id=new.business_id and id=new.parent_id;
        if not found then raise sqlstate 'PT409' using message='Missing parent'; end if;
        new.retain_until=prior.retain_until;
        new.learnable=prior.learnable;
        if new.input->>'reviewer' is not null then
            new.requested_by=(new.input->>'reviewer')::uuid;
            new.event_source='owner-api';
        end if;
    elsif new.kind in ('reply','review_feedback') then
        new.event_type='customer'; new.event_source='instagram';
    elsif new.kind='catalog_change' then
        new.event_type='business'; new.event_source='catalog';
    elsif new.kind='performance' or new.input ? 'outcome_id' then
        new.event_type='performance'; new.event_source='outcomes';
    elsif new.input ? 'studio_schedule' or new.input->>'scheduled_trigger'='true' then
        new.event_type='schedule'; new.event_source='calendar';
    elsif new.kind='index' then
        new.event_type='business'; new.event_source='memory';
    end if;
    return new;
end $$;
create trigger assign_event_origin before insert on public.marketing_jobs
    for each row execute function public.event_origin();

-- Keep owner identity out of the model payload and recheck membership before queueing.
create function public.enqueue_owner(tenant uuid, actor uuid, task text, payload jsonb,
                                    dedupe_key text, previous uuid default null)
returns public.marketing_jobs language plpgsql security definer set search_path='' as $$
declare item public.marketing_jobs;
begin
    if not exists(select 1 from public.business_members where business_id=tenant and user_id=actor and role='owner')
       or task not in ('brand','campaign','post','reply','insights','image','video','index','rebalance','directions')
       or (task='reply' and previous is null)
    then raise sqlstate 'PT409' using message='Unauthorized workflow'; end if;
    item=public.enqueue_marketing(tenant,dedupe_key,task,payload,previous);
    if item.requested_by is null and item.status='queued' then
        update public.marketing_jobs set requested_by=actor,event_source='owner-api' where id=item.id returning * into item;
    end if;
    return item;
end $$;

-- A verified source and stable ID map to one receipt, even after retention erases content.
create table public.intake_receipts (
    id uuid primary key default gen_random_uuid(),
    business_id uuid not null references public.businesses on delete cascade,
    source text not null,
    event_key text not null,
    kind text not null,
    occurred_at timestamptz not null,
    job_id uuid not null,
    disposition text not null,
    created_at timestamptz not null default now(),
    unique(business_id,source,event_key),
    foreign key (business_id,job_id) references public.marketing_jobs(business_id,id) on delete cascade
);

-- Product writes, including the original product API, emit a lightweight impact check.
create function public.catalog_trigger() returns trigger language plpgsql security definer set search_path='' as $$
declare p public.products;
begin
    if tg_op='DELETE' then p=old; else p=new; end if;
    if exists(select 1 from public.businesses where id=p.business_id) then
        perform public.enqueue_marketing(p.business_id,'product:'||p.id::text||':'||lower(tg_op)||':'||p.updated_at::text,
            'catalog_change',jsonb_build_object('product_id',p.id,'operation',lower(tg_op),'changed_at',p.updated_at));
    end if;
    return null;
end $$;
create trigger catalog_event after insert or update or delete on public.products
    for each row execute function public.catalog_trigger();

-- Keep the existing explicit insights follow-up. Other results get a local performance check.
create function public.performance_trigger() returns trigger language plpgsql security definer set search_path='' as $$
begin
    if not new.follow_up and (tg_op='INSERT' or new.value is distinct from old.value) then
        perform public.enqueue_marketing(new.business_id,'metric:'||new.id::text||':'||new.observed_at::text,
            'performance',jsonb_build_object('measurement_id',new.id,'value',new.value,'observed_at',new.observed_at,
            'previous',case when tg_op='UPDATE' then jsonb_build_object('value',old.value,'observed_at',old.observed_at) end));
    end if;
    return null;
end $$;
create trigger metric_event after insert or update on public.marketing_outcomes
    for each row execute function public.performance_trigger();

create function public.accept_input(tenant uuid, origin text, event_id text, event_kind text,
    happened timestamptz, payload jsonb, hold_reason text default null)
returns public.intake_receipts language plpgsql security definer set search_path='' as $$
declare
    receipt public.intake_receipts; item public.marketing_jobs; prefs public.intake_settings;
    permission public.customer_permissions; product public.products; metric public.marketing_outcomes;
    private boolean; permitted boolean; deadline timestamptz; key text;
begin
    perform pg_advisory_xact_lock(hashtextextended(tenant::text||origin||event_id,0));
    select * into receipt from public.intake_receipts
      where business_id=tenant and source=origin and event_key=event_id;
    if found then
        if receipt.kind<>event_kind then raise sqlstate 'PT409' using message='Event ID reused'; end if;
        return receipt;
    end if;
    if event_kind in ('reply','review_feedback') then
        key=case when origin='instagram' then event_id else 'input:'||origin||':'||event_id end;
        select * into item from public.marketing_jobs where business_id=tenant and request_key=key;
        if not found then
            private=event_kind='review_feedback' or payload->>'channel'='dm';
            select * into prefs from public.intake_settings where business_id=tenant;
            perform pg_advisory_xact_lock(hashtextextended(tenant::text||(payload->>'participant'),1));
            select * into permission from public.customer_permissions where business_id=tenant
                and participant=(payload->>'participant')::uuid;
            if private then
                deadline=happened+make_interval(days=>least(coalesce(prefs.private_days,30),
                    (select (data->>'private_message_days')::int from public.brand_profiles where business_id=tenant)));
            end if;
            if event_kind='review_feedback' and not coalesce((payload->>'consent')::boolean,false) then
                hold_reason='Missing consent';
                payload='{"expired":true}'::jsonb;
            elsif permission.contact=false or (payload->>'channel'='dm' and prefs.direct_messages=false)
               or (payload->>'channel'='comment' and prefs.comments=false) or deadline<=now() then
                hold_reason='Contact disabled or event expired';
                payload='{"expired":true}'::jsonb;
            elsif (select count(*) from public.marketing_jobs where business_id=tenant
                    and kind in ('reply','review_feedback') and version=1
                    and input->>'participant'=payload->>'participant'
                    and created_at>=now()-interval '1 minute')>=coalesce(prefs.messages_per_minute,15) then
                hold_reason='Sender rate limit';
                payload=payload-'brief';
            end if;
            permitted=coalesce(permission.learning,true) and hold_reason is null and
                case when event_kind='review_feedback' then coalesce((payload->>'consent')::boolean,false)
                     when private then coalesce(prefs.learn_private,false) else coalesce(prefs.learn_comments,true) end;
            item=public.enqueue_marketing(tenant,key,event_kind,payload,null,hold_reason is not null);
            update public.marketing_jobs set event_source=origin,occurred_at=happened,learnable=permitted,
                retain_until=deadline,reason=hold_reason where id=item.id returning * into item;
        end if;
    elsif event_kind='product' then
        update public.products set
            stock=case when payload ? 'stock' then (payload->>'stock')::int else stock end,
            price=case when payload ? 'price' then (payload->>'price')::numeric else price end,
            valid_until=case when payload ? 'valid_until' then (payload->>'valid_until')::timestamptz else valid_until end,
            updated_at=clock_timestamp()
        where business_id=tenant and id=(payload->>'product_id')::uuid
          and updated_at=(payload->>'updated_at')::timestamptz
          and (not (payload ? 'price') or currency=payload->>'currency') returning * into product;
        if not found then raise sqlstate 'PT409' using message='Stale or missing product'; end if;
        select * into item from public.marketing_jobs where business_id=tenant
            and request_key='product:'||product.id::text||':update:'||product.updated_at::text;
    elsif event_kind='outcome' then
        if payload->>'job_id' is not null and not exists (select 1 from public.marketing_jobs
            where business_id=tenant and id=(payload->>'job_id')::uuid and kind in ('reply','post') and status='sent' and sent_at<=happened)
        then raise sqlstate 'PT409' using message='Unconfirmed attribution'; end if;
        if payload->>'decision_id' is not null and not exists (select 1 from public.owner_decisions
            where business_id=tenant and id=(payload->>'decision_id')::uuid and created_at<=happened)
        then raise sqlstate 'PT409' using message='Decision unavailable'; end if;
        insert into public.marketing_outcomes(business_id,source_id,job_id,metric,value,observed_at,
            source,customer_id,decision_id,window_start,currency)
        values(tenant,event_id,(payload->>'job_id')::uuid,payload->>'metric',(payload->>'value')::numeric,
            happened,payload->>'source',(payload->>'customer_id')::uuid,(payload->>'decision_id')::uuid,
            (payload->>'window_start')::timestamptz,payload->>'currency') returning * into metric;
        select * into item from public.marketing_jobs where business_id=tenant
            and request_key='metric:'||metric.id::text||':'||metric.observed_at::text;
    else
        raise sqlstate 'PT409' using message='Unknown source workflow';
    end if;
    if event_kind in ('product','outcome') then
        update public.marketing_jobs set event_source=origin,occurred_at=happened where id=item.id;
    end if;
    insert into public.intake_receipts(business_id,source,event_key,kind,occurred_at,job_id,disposition)
        values(tenant,origin,event_id,event_kind,happened,item.id,
               case when item.status='quarantined' then 'quarantined' else 'accepted' end)
        returning * into receipt;
    return receipt;
end $$;

-- Withdrawal stops pending processing. Cleared messages leave only the dedupe receipt.
create function public.apply_customer_permission() returns trigger language plpgsql security definer set search_path='' as $$
begin
    perform pg_advisory_xact_lock(hashtextextended(new.business_id::text||new.participant::text,1));
    if not new.contact then
        update public.marketing_jobs set input='{"expired":true}'::jsonb,result=null,
            status=case when status in ('sent','uncertain') then status else 'cancelled' end,
            updated_at=now(),learnable=false,reason=null,retain_until=null
        where business_id=new.business_id and kind in ('reply','review_feedback')
          and input->>'participant'=new.participant::text and status<>'sending';
    elsif not new.learning then
        update public.marketing_jobs set learnable=false, status=status
        where business_id=new.business_id and kind in ('reply','review_feedback')
          and input->>'participant'=new.participant::text and learnable;
    end if;
    return null;
end $$;
create trigger consent_change after insert or update on public.customer_permissions
    for each row execute function public.apply_customer_permission();

-- Expire both DM and review data without retaining a second copy in the receipt.
alter function public.expire_marketing_data() rename to expire_prior_marketing_data;
create function public.expire_marketing_data() returns void language plpgsql set search_path='' as $$
begin
    perform public.expire_prior_marketing_data();
    update public.marketing_jobs set retain_until=null,learnable=false
        where input ? 'expired' and retain_until is not null;
    update public.marketing_jobs set input='{"expired":true}'::jsonb,result=null,reason=null,
        status=case when status in ('sent','uncertain') then status else 'cancelled' end,
        updated_at=now(),learnable=false,retain_until=null
    where status<>'sending' and (retain_until<=now() or
        (kind in ('reply','review_feedback') and exists(select 1 from public.customer_permissions p
         where p.business_id=marketing_jobs.business_id and not p.contact
         and p.participant::text=marketing_jobs.input->>'participant')));
    update public.marketing_assets a set visual=null where a.visual is not null
        and exists(select 1 from public.brand_memory m where m.business_id=a.business_id
            and m.asset_id=a.id and m.retired)
        and not exists(select 1 from public.brand_memory m where m.business_id=a.business_id
            and m.asset_id=a.id and not m.retired and m.deleted_at is null);
end $$;

-- Remove the text vector on retirement, even before the next maintenance pass.
create function public.clear_retired_embedding() returns trigger language plpgsql set search_path='' as $$
begin
    if new.retired then new.embedding=null; end if;
    return new;
end $$;
create trigger retire_vector before update on public.brand_memory for each row
    execute function public.clear_retired_embedding();

do $$
declare t text;
begin
    foreach t in array array['brand_examples','brand_direction','intake_settings','customer_permissions','intake_receipts'] loop
        execute format('alter table public.%I enable row level security',t);
        execute format('revoke all on public.%I from public,anon,authenticated,service_role',t);
        execute format('grant select on public.%I to service_role',t);
        if t<>'intake_receipts' then
            execute format('grant insert,update on public.%I to service_role',t);
        end if;
    end loop;
end $$;
create trigger intake_hook after insert on public.intake_receipts
    for each row execute function public.emit_workflow_event();
create trigger example_hook after insert or update on public.brand_examples
    for each row execute function public.emit_workflow_event();
create trigger observe_reviews after insert or update of status on public.marketing_jobs
    for each row when (new.kind='review_feedback') execute function public.request_learning();

revoke execute on function public.check_example_assets,public.apply_direction,public.catalog_trigger,
    public.event_origin,public.enqueue_owner,public.accept_input,public.performance_trigger,
    public.apply_customer_permission,public.clear_retired_embedding,public.expire_marketing_data
    from public,anon,authenticated;
grant execute on function public.accept_input,public.enqueue_owner,public.expire_marketing_data to service_role;
commit;
