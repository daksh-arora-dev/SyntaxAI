-- Keep the single dispatch fence on the carousel parent.
begin;
create or replace function public.require_media_review() returns trigger language plpgsql security definer set search_path='' as $$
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
       or (coalesce(new.result#>>'{concept,format}',new.input#>>'{planned_post,format}','')='carousel'
           and (jsonb_array_length(receipt.files)<2 or jsonb_array_length(receipt.files) is distinct from
               jsonb_array_length(coalesce(new.result#>'{concept,slides}',new.input#>'{planned_post,slides}'))))
       or (jsonb_array_length(receipt.files)>1 and
           coalesce(new.result#>>'{concept,format}',new.input#>>'{planned_post,format}','')<>'carousel') then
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

create table public.instagram_samples (
    business_id uuid not null, job_id uuid not null, metric text not null,
    observed_at timestamptz not null, value numeric not null,
    primary key(business_id,job_id,metric,observed_at),
    foreign key(business_id,job_id) references public.marketing_jobs(business_id,id) on delete cascade
);
alter table public.instagram_samples enable row level security;
revoke all on public.instagram_samples from public,anon,authenticated,service_role;
grant select on public.instagram_samples to service_role;
insert into public.instagram_samples select business_id,job_id,metric,observed_at,value
from public.marketing_outcomes where source='instagram' and job_id is not null on conflict do nothing;

create function public.capture_instagram_sample() returns trigger language plpgsql security definer set search_path='' as $$
begin
    if tg_op='UPDATE' and old.observed_at>=new.observed_at then
        raise sqlstate 'PT409' using message='Stale reading';
    end if;
    insert into public.instagram_samples values(new.business_id,new.job_id,new.metric,new.observed_at,new.value);
    return new;
end $$;
create trigger capture_instagram_sample after insert or update on public.marketing_outcomes
for each row when(new.source='instagram' and new.job_id is not null) execute function public.capture_instagram_sample();
revoke execute on function public.capture_instagram_sample from public,anon,authenticated;
-- Run lag before date filtering. An unknown initial baseline is never a measured increase.
create view public.instagram_changes with (security_invoker=true) as
select *, value-lag(value) over(partition by business_id,job_id,metric order by observed_at) as delta
from public.instagram_samples;
revoke all on public.instagram_changes from public,anon,authenticated;
grant select on public.instagram_changes to service_role;

create table public.instagram_connections (
    business_id uuid primary key references public.businesses on delete cascade,
    account_id text unique not null, secret_id uuid not null, expires_at timestamptz not null,
    updated_at timestamptz not null default now()
);
alter table public.instagram_connections enable row level security;
revoke all on public.instagram_connections from public,anon,authenticated,service_role;
grant select on public.instagram_connections to service_role;

-- Vault is required only for app-managed connections. Environment mappings continue to work.
create function public.instagram_token(tenant uuid) returns text language plpgsql security definer set search_path='' as $$
declare token text;
begin
    select decrypted_secret into token from vault.decrypted_secrets s join public.instagram_connections c
        on s.id=c.secret_id where c.business_id=tenant and c.expires_at>now();
    return token;
end $$;
create function public.save_instagram(tenant uuid, actor uuid, identifier text, token text, expires timestamptz,
    expected timestamptz default null) returns void language plpgsql security definer set search_path='' as $$
declare link public.instagram_connections; secret uuid;
begin
    perform pg_advisory_xact_lock(hashtextextended(tenant::text,73));
    select * into link from public.instagram_connections where business_id=tenant for update;
    if actor is null then
        if expected is null or link.updated_at is distinct from expected or identifier is distinct from link.account_id
           or token is null then raise sqlstate 'PT409' using message='Stale connection'; end if;
    elsif not exists(select from public.business_members where business_id=tenant and user_id=actor and role='owner')
        then raise sqlstate 'PT409' using message='Owner required'; end if;
    delete from public.instagram_connections where business_id=tenant;
    if token is not null then
        select vault.create_secret(token) into secret;
        insert into public.instagram_connections values(tenant,identifier,secret,expires,clock_timestamp());
    end if;
end $$;
create function public.remove_instagram_token() returns trigger language plpgsql security definer set search_path='' as $$
begin delete from vault.secrets where id=old.secret_id; return old; end $$;
create trigger clear_instagram after delete on public.instagram_connections
    for each row execute function public.remove_instagram_token();
revoke execute on function public.save_instagram,public.instagram_token,public.remove_instagram_token from public,anon,authenticated;
grant execute on function public.save_instagram,public.instagram_token to service_role;
commit;
