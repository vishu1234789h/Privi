begin;
insert into storage.buckets(id,name,public,file_size_limit,allowed_mime_types) values('privi-premium','privi-premium',false,52428800,array['video/mp4','video/webm']);
create table public.privi_films(
 id uuid primary key default gen_random_uuid(),title text not null check(char_length(title) between 1 and 150),
 description text not null default '',object_path text not null unique check(object_path ~ '^[a-zA-Z0-9][a-zA-Z0-9_/-]*[.](mp4|webm)$' and position('..' in object_path)=0),
 genre text not null default 'Horror' check(genre='Horror'),published boolean not null default false,created_at timestamptz not null default now()
);
alter table public.privi_films enable row level security;
revoke all on public.privi_films from public,anon,authenticated;
grant select on public.privi_films to authenticated;
create policy "Read entitled horror catalogue" on public.privi_films for select to authenticated using (
 (select privi_private.is_owner()) or (published and exists(select 1 from public.privi_memberships m where m.customer_id=(select auth.uid()) and m.valid_until>now()))
);
create policy "Read entitled private films" on storage.objects for select to authenticated using (
 bucket_id='privi-premium' and ((select privi_private.is_owner()) or exists(select 1 from public.privi_films f where f.object_path=storage.objects.name and f.published and exists(select 1 from public.privi_memberships m where m.customer_id=(select auth.uid()) and m.valid_until>now())))
);
commit;