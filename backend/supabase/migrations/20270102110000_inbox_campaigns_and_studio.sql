begin;
-- A second worker loop can take a reply even when the FIFO consumer is rendering.
-- The ordinary queue drops obsolete messages. This consumer reclaims its own expired leases.
create index priority_replies on public.marketing_jobs(created_at)
    where kind='reply' and status in ('running','queued');
create function public.claim_priority_reply() returns jsonb language plpgsql security definer set search_path='' as $$
declare item public.marketing_jobs;
begin
    select * into item from public.marketing_jobs where kind='reply'
      and (status='queued' or (status='running' and updated_at<=now()-interval '15 minutes'))
      order by created_at limit 1 for update skip locked;
    if not found then return null; end if;
    update public.marketing_jobs set attempts=attempts+1,updated_at=now(),
        status=case when attempts>=3 then 'failed' else 'running' end
        where id=item.id returning * into item;
    if item.status='failed' then return null; end if;
    return jsonb_build_object('job',to_jsonb(item));
end $$;

alter table public.intake_receipts add column reviewed_by uuid references auth.users on delete set null,
    add column reviewed_at timestamptz, add column replacement_id uuid references public.intake_receipts;
create function public.flag_quarantined_receipt() returns trigger language plpgsql security definer set search_path='' as $$
begin
    update public.intake_receipts set disposition='quarantined' where business_id=new.business_id
        and job_id=new.id and disposition='accepted';
    return null;
end $$;
create trigger flag_quarantined after update of status on public.marketing_jobs
    for each row when(new.status='quarantined' and old.status<>'quarantined')
    execute function public.flag_quarantined_receipt();
revoke execute on function public.flag_quarantined_receipt from public,anon,authenticated;
update public.intake_receipts r set disposition='quarantined' from public.marketing_jobs j
    where j.business_id=r.business_id and r.job_id=j.id and j.status='quarantined' and r.disposition='accepted';

create function public.review_quarantine(tenant uuid, actor uuid, receipt uuid, replacement text)
returns public.intake_receipts language plpgsql security definer set search_path='' as $$
declare source_row public.intake_receipts; item public.marketing_jobs; fresh public.intake_receipts;
begin
    select * into source_row from public.intake_receipts where business_id=tenant and id=receipt
        and disposition='quarantined' for update;
    if not found or not exists(select from public.business_members where business_id=tenant and user_id=actor and role='owner')
        then raise sqlstate 'PT409' using message='Case unavailable'; end if;
    select * into strict item from public.marketing_jobs where business_id=tenant and id=source_row.job_id for update;
    if replacement is not null then
        if item.input ? 'expired' or item.retain_until<=now() or item.input->>'participant' is null
          or item.status<>'quarantined' or item.input ? 'reprocessed'
          or length(btrim(replacement)) not between 1 and 4000 then
            raise sqlstate 'PT409' using message='Input expired'; end if;
        fresh=public.accept_input(tenant,source_row.source,'review:'||receipt,item.kind,item.occurred_at,
          (item.input-'fingerprint')||jsonb_build_object('brief',replacement,'reprocessed',true));
        if fresh.disposition<>'accepted' then raise sqlstate 'PT409' using message='Intake still blocked'; end if;
        update public.marketing_jobs set learnable=false,retain_until=least(retain_until,item.retain_until)
          where business_id=tenant and id=fresh.job_id;
    end if;
    update public.marketing_jobs set input='{"expired":true}',result=null,updated_at=now()
      where id=item.id and business_id=tenant;
    update public.intake_receipts set reviewed_by=actor,reviewed_at=now(),replacement_id=fresh.id,
        disposition=case when fresh.id is null then 'dismissed' else 'reprocessed' end
        where id=receipt returning * into source_row;
    return source_row;
end $$;

alter table public.owner_decisions add column campaign_job_id uuid,
    add foreign key(business_id,campaign_job_id) references public.marketing_jobs(business_id,id);
create function public.start_decision_campaign() returns trigger language plpgsql security definer set search_path='' as $$
declare plan public.marketing_jobs;
begin
    plan=public.enqueue_owner(new.business_id,new.author,'campaign',
      jsonb_build_object('brief',concat_ws(' ',new.title,new.goal),'count',3,'slots','[]'::jsonb,
                         'decision_id',new.id,'auto_generate',false),'decision:'||new.id);
    new.campaign_job_id=plan.id;
    return new;
end $$;
create trigger decision_campaign before insert on public.owner_decisions
    for each row when (new.action='campaign') execute function public.start_decision_campaign();

create or replace function public.record_creative_feedback() returns trigger language plpgsql set search_path='' as $$
begin
    update public.creative_sessions set revision=new.revision, updated_at=now()
     where business_id=new.business_id and id=new.session_id and revision=new.revision-1;
    if not found then raise sqlstate 'PT409' using message='Stale session'; end if;
    if new.action in ('remember','forget','lock','unlock') and exists(
        select from public.creative_sessions where id=new.session_id and campaign_id is not null) then
        update public.brand_profiles set revision=gen_random_uuid(),updated_at=now() where business_id=new.business_id;
        return new;
    end if;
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

create view public.campaign_preferences with (security_invoker=true) as
select distinct on (f.business_id,s.campaign_id,f.style,f.action in ('lock','unlock'))
    f.business_id,s.campaign_id,f.id,f.style,f.action,f.instruction,f.expires_at
    from public.creative_feedback f join public.creative_sessions s on s.id=f.session_id and s.business_id=f.business_id
    where s.campaign_id is not null and f.action in ('lock','unlock','remember','forget')
    order by f.business_id,s.campaign_id,f.style,f.action in ('lock','unlock'),f.created_at desc,f.revision desc;
revoke all on public.campaign_preferences from public,anon,authenticated;
grant select on public.campaign_preferences to service_role;

create function public.studio_feedback() returns trigger language plpgsql security definer set search_path='' as $$
declare session public.creative_sessions; v jsonb; note jsonb;
begin
    if new.input->>'session_id' is null or new.result->'studio' is null then return null; end if;
    if tg_op='UPDATE' and new.result#>'{studio,current}' is not distinct from old.result#>'{studio,current}'
        then return null; end if;
    v=new.result#>'{studio,versions,-1}';
    note=v->'feedback_event';
    if note is null then return null; end if;
    select * into strict session from public.creative_sessions where id=(new.input->>'session_id')::uuid
        and business_id=new.business_id and thread_id is null and (campaign_id is null or
        campaign_id=(new.input->>'campaign_id')::uuid) for update;
    insert into public.creative_feedback(business_id,session_id,revision,author,action,instruction,
        job_id,evidence_key,style,refs)
    values(new.business_id,session.id,session.revision+1,(note->>'actor')::uuid,note->>'action',
           note->>'instruction',new.id,coalesce((new.input->>'root')::uuid,new.id),
           coalesce(new.input->>'style',''),array(select jsonb_array_elements_text(v->'refs')::uuid));
    return null;
end $$;
create trigger studio_feedback after insert or update of result on public.marketing_jobs
    for each row when (new.kind='post') execute function public.studio_feedback();

revoke execute on function public.claim_priority_reply,public.review_quarantine,public.start_decision_campaign,
    public.studio_feedback from public,anon,authenticated;
grant execute on function public.claim_priority_reply,public.review_quarantine to service_role;
-- Serialize a stop request with the next batch insert. Existing drafts stay editable.
alter table public.marketing_jobs add column renewal_stopped boolean not null default false;
create function public.guard_renewal() returns trigger language plpgsql set search_path='' as $$
declare prior public.marketing_jobs;
begin
    select * into prior from public.marketing_jobs where business_id=new.business_id
        and id=(new.input->>'previous_campaign')::uuid and status='ready' and kind='campaign' for update;
    if not found or prior.renewal_stopped or prior.input->>'replenish' is distinct from 'true' or prior.result ? 'drafts_queued'
        then raise sqlstate 'PT409' using message='Campaign stopped'; end if;
    return new;
end $$;
create trigger guard_renewal before insert on public.marketing_jobs
    for each row when(new.kind='campaign' and new.input ? 'previous_campaign') execute function public.guard_renewal();
revoke execute on function public.guard_renewal from public,anon,authenticated;
commit;
