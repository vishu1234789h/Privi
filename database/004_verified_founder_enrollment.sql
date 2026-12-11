begin;
create table privi_private.founder_enrollment (
 singleton boolean primary key default true check(singleton),
 verified_email text not null check(verified_email=lower(trim(verified_email))),
 claimed_user uuid references auth.users(id) on delete restrict
);
alter table privi_private.founder_enrollment enable row level security;
revoke all on privi_private.founder_enrollment from public,anon,authenticated;
create function privi_private.claim_founder() returns boolean
language plpgsql security definer set search_path='' as $$
declare uid uuid:=(select auth.uid()); address text; enrolled uuid; allowed text;
begin
 if uid is null then return false;end if;
 select lower(u.email) into address from auth.users u
 where u.id=uid and u.email_confirmed_at is not null and not u.is_anonymous
 and exists(select 1 from auth.sessions s where s.user_id=uid and s.id::text=(select auth.jwt()->>'session_id'));
 if address is null then return false;end if;
 select verified_email,claimed_user into allowed,enrolled from privi_private.founder_enrollment where singleton for update;
 if not found or address<>allowed or (enrolled is not null and enrolled<>uid) then return false;end if;
 if enrolled is null then
  insert into privi_private.owners(user_id) values(uid) on conflict do nothing;
  update privi_private.founder_enrollment set claimed_user=uid where singleton;
 end if;
 return privi_private.is_owner();
end;$$;
create function public.privi_claim_founder() returns boolean language sql security invoker set search_path='' as $$ select privi_private.claim_founder() $$;
revoke all on function privi_private.claim_founder(),public.privi_claim_founder() from public,anon,authenticated;
grant execute on function privi_private.claim_founder(),public.privi_claim_founder() to authenticated;
create or replace function privi_private.sales_open() returns boolean language sql stable security definer set search_path='' as $$
select coalesce((select payments_enabled from privi_private.launch_config where singleton),false)
and exists(select 1 from public.privi_films f join storage.objects o on o.bucket_id='privi-premium' and o.name=f.object_path where f.published and f.genre='Horror');
$$;
commit;