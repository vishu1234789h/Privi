begin;
create function privi_private.owner_overview() returns jsonb language plpgsql stable security definer set search_path='' as $$
begin
 if not privi_private.is_owner() then raise exception 'Founder access required'; end if;
 return jsonb_build_object(
 'registered', (select count(*) from auth.users where not is_anonymous),
 'verified', (select count(*) from auth.users where email_confirmed_at is not null and not is_anonymous),
 'active_memberships',(select count(*) from public.privi_memberships where valid_until>now()),
 'pending_payments',(select count(*) from public.privi_payment_requests where status='pending'),
 'published_films',(select count(*) from public.privi_films where published),
 'draft_films',(select count(*) from public.privi_films where not published),
 'customers',coalesce((select jsonb_agg(to_jsonb(c)) from (select u.email,u.created_at,(u.email_confirmed_at is not null) as verified,u.last_sign_in_at,m.valid_until from auth.users u left join public.privi_memberships m on m.customer_id=u.id where not u.is_anonymous order by u.created_at desc limit 50) c),'[]'::jsonb));
end;$$;
create function public.privi_owner_overview() returns jsonb language sql stable security invoker set search_path='' as $$select privi_private.owner_overview()$$;
revoke all on function privi_private.owner_overview(),public.privi_owner_overview() from public,anon,authenticated;
grant execute on function privi_private.owner_overview(),public.privi_owner_overview() to authenticated;
commit;