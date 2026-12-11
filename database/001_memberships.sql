-- PRIVI: apply only to a dedicated Supabase project. No real payments are enabled by this migration.
begin;
create table public.privi_payment_requests (
 id uuid primary key default gen_random_uuid(),
 customer_id uuid not null references auth.users(id) on delete restrict,
 utr text not null unique check (utr ~ '^[A-Z0-9]{10,35}$'),
 amount_paise integer not null default 9900 check (amount_paise=9900),
 status text not null default 'pending' check (status in ('pending','approved','rejected')),
 submitted_at timestamptz not null default now(),
 reviewed_at timestamptz,
 check ((status='pending' and reviewed_at is null) or (status<>'pending' and reviewed_at is not null))
);
create table public.privi_memberships (
 customer_id uuid primary key references auth.users(id) on delete restrict,
 valid_until timestamptz not null,
 updated_at timestamptz not null default now()
);
alter table public.privi_payment_requests enable row level security;
alter table public.privi_memberships enable row level security;
revoke all on public.privi_payment_requests,public.privi_memberships from public,anon,authenticated;
grant select on public.privi_payment_requests,public.privi_memberships to authenticated;
create policy "Customer reads own requests" on public.privi_payment_requests for select to authenticated using (customer_id=(select auth.uid()));
create policy "Customer reads own membership" on public.privi_memberships for select to authenticated using (customer_id=(select auth.uid()));
-- Server must check feature flag, authenticated user, availability of paid content and rate limits before submission.
create function public.privi_submit_payment(p_customer uuid,p_utr text) returns uuid
language plpgsql security definer set search_path='' as $$
declare v_id uuid; v_utr text:=upper(trim(p_utr));
begin
 if p_customer is null or v_utr is null or v_utr !~ '^[A-Z0-9]{10,35}$' then raise exception 'Invalid payment reference';end if;
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(p_customer::text,0));
 if exists(select 1 from public.privi_payment_requests where customer_id=p_customer and status='pending') then raise exception 'A request is already pending';end if;
 insert into public.privi_payment_requests(customer_id,utr) values(p_customer,v_utr) returning id into v_id;
 return v_id;
end;$$;
-- Call only after founder verifies actual incoming ₹99 credit and unique transaction in bank/UPI records.
-- Atomic status transition prevents double credit, including concurrent approval attempts.
create function public.privi_review_payment(p_id uuid,p_approve boolean) returns timestamptz
language plpgsql security definer set search_path='' as $$
declare v_customer uuid;v_until timestamptz;
begin
 if p_approve is null then raise exception 'Explicit decision required';end if;
 update public.privi_payment_requests set status=case when p_approve then 'approved' else 'rejected' end, reviewed_at=now()
 where id=p_id and status='pending' returning customer_id into v_customer;
 if not found then raise exception 'Request missing or already reviewed';end if;
 if not p_approve then return null;end if;
 insert into public.privi_memberships(customer_id,valid_until) values(v_customer,now()+interval '30 days')
 on conflict(customer_id) do update set valid_until=greatest(public.privi_memberships.valid_until,now())+interval '30 days',updated_at=now()
 returning valid_until into v_until;
 return v_until;
end;$$;
revoke all on function public.privi_submit_payment(uuid,text) from public,anon,authenticated;
revoke all on function public.privi_review_payment(uuid,boolean) from public,anon,authenticated;
grant execute on function public.privi_submit_payment(uuid,text),public.privi_review_payment(uuid,boolean) to service_role;
commit;
