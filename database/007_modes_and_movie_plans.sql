begin;
create table public.privi_modes (
 code text primary key, label text not null, price_paise integer not null check(price_paise>0),
 max_minutes integer not null check(max_minutes between 1 and 30),
 movie_count integer not null check(movie_count>0), renewal_days integer check(renewal_days=30),
 available boolean not null default false check(not available)
);
alter table public.privi_modes enable row level security;
revoke all on public.privi_modes from public,anon,authenticated;
grant select on public.privi_modes to anon,authenticated;
create policy "Read planned mode catalogue" on public.privi_modes for select to anon,authenticated using(true);
insert into public.privi_modes(code,label,price_paise,max_minutes,movie_count,renewal_days) values
 ('trial','First Movie Pass',1000,1,1,null),('spark','Spark',3900,3,1,null),('studio','Studio',9900,10,1,null),('pro','Director Pro',29900,15,3,30),('hyper','Hyper Cinema',69900,30,5,30);
create table public.privi_movie_plans (
 id uuid primary key default gen_random_uuid(), customer_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
 title text not null check(char_length(title) between 1 and 100), genre text not null check(char_length(genre) between 1 and 40),
 duration_minutes integer not null check(duration_minutes between 1 and 30),
 plan jsonb not null check(jsonb_typeof(plan)='object' and octet_length(plan::text)<=250000),
 created_at timestamptz not null default now()
);
alter table public.privi_movie_plans enable row level security;
revoke all on public.privi_movie_plans from public,anon,authenticated;
grant select,insert,delete on public.privi_movie_plans to authenticated;
create policy "Customers read only own movie plans" on public.privi_movie_plans for select to authenticated using(customer_id=(select auth.uid()));
create policy "Customers remove only own movie plans" on public.privi_movie_plans for delete to authenticated using(customer_id=(select auth.uid()));
create policy "Customers save only own movie plans" on public.privi_movie_plans for insert to authenticated with check(customer_id=(select auth.uid()));
create index privi_movie_plans_customer_created_idx on public.privi_movie_plans(customer_id,created_at desc);
create table public.privi_plan_grants(
 id uuid primary key default gen_random_uuid(), customer_id uuid not null references auth.users(id) on delete cascade,
 mode_code text not null references public.privi_modes(code), movies_remaining integer not null check(movies_remaining>=0),
 valid_until timestamptz, created_at timestamptz not null default now()
);
alter table public.privi_plan_grants enable row level security;
revoke all on public.privi_plan_grants from public,anon,authenticated;
grant select on public.privi_plan_grants to authenticated;
create policy "Customers read own future plan entitlements" on public.privi_plan_grants for select to authenticated using(customer_id=(select auth.uid()));
create index privi_plan_grants_customer_idx on public.privi_plan_grants(customer_id);
commit;