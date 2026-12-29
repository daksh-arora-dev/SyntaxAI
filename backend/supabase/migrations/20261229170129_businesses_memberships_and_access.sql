begin;

create table public.businesses (
    id uuid primary key default gen_random_uuid(),
    name text not null check (name ~ '[^[:space:]]'),
    created_at timestamptz not null default now()
);

create table public.business_members (
    business_id uuid not null references public.businesses(id) on delete cascade,
    user_id uuid not null references auth.users(id) on delete restrict,
    role text not null default 'member' check (role in ('owner', 'member')),
    joined_at timestamptz not null default now(),
    primary key (business_id, user_id)
);

create index business_members_by_user on public.business_members (user_id, business_id);

alter table public.businesses enable row level security;
alter table public.business_members enable row level security;

-- Only the creation function below can insert rows on behalf of a user.
revoke all on public.businesses, public.business_members from public, anon, authenticated;
grant select on public.businesses, public.business_members to authenticated;
grant update (name) on public.businesses to authenticated;

create policy "Users can read their own memberships"
on public.business_members for select to authenticated
using (user_id = (select auth.uid()));

create policy "Members can read their businesses"
on public.businesses for select to authenticated
using (
    id in (
        select business_id from public.business_members
        where user_id = (select auth.uid())
    )
);

create policy "Owners can rename their businesses"
on public.businesses for update to authenticated
using (
    id in (
        select business_id from public.business_members
        where user_id = (select auth.uid()) and role = 'owner'
    )
);

-- Create the first membership atomically, before the business is visible via RLS.
create function public.create_business(business_name text)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
    owner_id uuid := auth.uid();
    new_business_id uuid;
begin
    if owner_id is null then
        raise exception 'Sign-in required' using errcode = '42501';
    end if;

    insert into public.businesses (name)
    values (btrim(business_name))
    returning id into new_business_id;

    insert into public.business_members (business_id, user_id, role)
    values (new_business_id, owner_id, 'owner');

    return new_business_id;
end;
$$;

revoke all on function public.create_business(text) from public, anon, authenticated;
grant execute on function public.create_business(text) to authenticated;

commit;
