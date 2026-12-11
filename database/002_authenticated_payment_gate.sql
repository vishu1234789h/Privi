begin;
create schema if not exists privi_private;
revoke all on schema privi_private from public,anon,authenticated;
create table privi_private.launch_config(singleton boolean primary key default true check(singleton), payments_enabled boolean not null default false);
alter table privi_private.launch_config enable row level security;
insert into privi_private.launch_config(singleton,payments_enabled) values(true,false);
create table privi_private.owners(user_id uuid primary key references auth.users(id) on delete cascade);
alter table privi_private.owners enable row level security;
grant usage on schema privi_private to authenticated;
create function privi_private.is_owner() returns boolean language sql stable security definer set search_path='' as $$
select exists(select 1 from privi_private.owners o join auth.users u on u.id=o.user_id where o.user_id=(select auth.uid()) and u.email_confirmed_at is not null and exists(select 1 from auth.sessions s where s.user_id=u.id and s.id::text=(select auth.jwt()->>'session_id')));
$$;
create function privi_private.sales_open() returns boolean language sql stable security definer set search_path='' as $$
select coalesce((select payments_enabled from privi_private.launch_config where singleton),false);
$$;
create function privi_private.submit_own(p_utr text) returns uuid language plpgsql security definer set search_path='' as $$
declare uid uuid:=(select auth.uid()); result uuid;
begin
 if uid is null or not exists(select 1 from auth.users u join auth.sessions s on s.user_id=u.id where u.id=uid and u.email_confirmed_at is not null and s.id::text=(select auth.jwt()->>'session_id')) then raise exception 'Verified account required';end if;
 if not privi_private.sales_open() then raise exception 'Payment collection disabled';end if;
 result:=public.privi_submit_payment(uid,p_utr);
 return result;
end;$$;
create function privi_private.review_own(p_id uuid,p_approve boolean) returns timestamptz language plpgsql security definer set search_path='' as $$
begin
 if not privi_private.is_owner() then raise exception 'Owner access required';end if;
 return public.privi_review_payment(p_id,p_approve);
end;$$;
create function public.privi_sales_status() returns boolean language sql stable security invoker set search_path='' as $$ select privi_private.sales_open() $$;
create function public.privi_owner_status() returns boolean language sql stable security invoker set search_path='' as $$ select privi_private.is_owner() $$;
create function public.privi_customer_submit(p_utr text) returns uuid language sql security invoker set search_path='' as $$ select privi_private.submit_own(p_utr) $$;
create function public.privi_owner_review(p_id uuid,p_approve boolean) returns timestamptz language sql security invoker set search_path='' as $$ select privi_private.review_own(p_id,p_approve) $$;
revoke all on function privi_private.is_owner(),privi_private.sales_open(),privi_private.submit_own(text),privi_private.review_own(uuid,boolean) from public,anon,authenticated;
grant execute on function privi_private.is_owner(),privi_private.sales_open(),privi_private.submit_own(text),privi_private.review_own(uuid,boolean) to authenticated;
revoke all on function public.privi_sales_status(),public.privi_owner_status(),public.privi_customer_submit(text),public.privi_owner_review(uuid,boolean) from public,anon,authenticated;
grant execute on function public.privi_sales_status(),public.privi_owner_status(),public.privi_customer_submit(text),public.privi_owner_review(uuid,boolean) to authenticated;
create policy "Founder reviews requests" on public.privi_payment_requests for select to authenticated using ((select privi_private.is_owner()));
commit;