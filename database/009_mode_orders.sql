begin;
create table public.privi_mode_orders (
 id uuid primary key default gen_random_uuid(), customer_id uuid not null references auth.users(id) on delete restrict,
 mode_code text not null references public.privi_modes(code), amount_paise integer not null check(amount_paise>0),
 utr text not null unique check(utr ~ '^[A-Z0-9]{10,35}$'),
 movie_count integer not null check(movie_count>0), max_minutes integer not null check(max_minutes between 1 and 30),
 renewal_days integer check(renewal_days=30), status text not null default 'pending' check(status in ('pending','approved','rejected')),
 created_at timestamptz not null default now(), reviewed_at timestamptz,
 check((status='pending')=(reviewed_at is null))
);
alter table public.privi_mode_orders enable row level security;
revoke all on public.privi_mode_orders from public,anon,authenticated;
grant select on public.privi_mode_orders to authenticated;
create policy "Own mode orders" on public.privi_mode_orders for select to authenticated using(customer_id=(select auth.uid()) or (select privi_private.is_owner()));
create index privi_mode_orders_customer_idx on public.privi_mode_orders(customer_id,created_at desc);
create unique index privi_one_pending_mode_order on public.privi_mode_orders(customer_id) where status='pending';
create unique index privi_one_trial_order on public.privi_mode_orders(customer_id) where mode_code='trial' and status in ('pending','approved');
alter table public.privi_plan_grants add column order_id uuid unique references public.privi_mode_orders(id) on delete restrict;
alter table public.privi_plan_grants add column max_minutes integer check(max_minutes between 1 and 30);
create function privi_private.create_mode_order(p_customer uuid,p_mode text,p_utr text) returns uuid language plpgsql security invoker set search_path='' as $$
declare m public.privi_modes%rowtype; v uuid; r text:=upper(trim(p_utr));
begin
 if p_customer is null or r is null or r !~ '^[A-Z0-9]{10,35}$' then raise exception 'Invalid payment reference';end if;
 select * into m from public.privi_modes where code=p_mode;
 if not found then raise exception 'Unknown movie mode';end if;
 if exists(select 1 from public.privi_payment_requests where utr=r) then raise exception 'Reference already used';end if;
 insert into public.privi_mode_orders(customer_id,mode_code,amount_paise,utr,movie_count,max_minutes,renewal_days) values(p_customer,m.code,m.price_paise,r,m.movie_count,m.max_minutes,m.renewal_days) returning id into v;
 return v;
end;$$;
create function privi_private.approve_mode_order(p_id uuid,p_approve boolean,p_received integer) returns uuid language plpgsql security invoker set search_path='' as $$
declare o public.privi_mode_orders%rowtype; g uuid;
begin
 if p_approve is null then raise exception 'Explicit review required';end if;
 select * into o from public.privi_mode_orders where id=p_id and status='pending' for update;
 if not found then raise exception 'Order missing or already reviewed';end if;
 if p_approve and p_received is distinct from o.amount_paise then raise exception 'Verified amount does not match order';end if;
 update public.privi_mode_orders set status=case when p_approve then 'approved' else 'rejected' end,reviewed_at=now() where id=o.id;
 if not p_approve then return null;end if;
 insert into public.privi_plan_grants(customer_id,mode_code,movies_remaining,valid_until,order_id,max_minutes)
 values(o.customer_id,o.mode_code,o.movie_count,case when o.renewal_days is not null then now()+make_interval(days=>o.renewal_days) else null end,o.id,o.max_minutes) returning id into g;
 return g;
end;$$;
revoke all on function privi_private.create_mode_order(uuid,text,text),privi_private.approve_mode_order(uuid,boolean,integer) from public,anon,authenticated;
-- No public submission/approval RPC yet: commercial service is deliberately closed.
commit;