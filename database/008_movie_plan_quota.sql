begin;
create function privi_private.guard_movie_plan() returns trigger language plpgsql security definer set search_path='' as $$
begin
 if new.customer_id is null or new.customer_id is distinct from (select auth.uid()) then raise exception 'Own account required';end if;
 if not exists(select 1 from auth.users u join auth.sessions s on s.user_id=u.id where u.id=new.customer_id and u.email_confirmed_at is not null and not u.is_anonymous and s.id::text=(select auth.jwt()->>'session_id')) then raise exception 'Verified active account required';end if;
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(new.customer_id::text,17));
 if (select count(*) from public.privi_movie_plans where customer_id=new.customer_id)>=20 then raise exception 'Maximum 20 saved plans; remove one before saving';end if;
 new.created_at=now();
 return new;
end;$$;
revoke all on function privi_private.guard_movie_plan() from public,anon,authenticated;
create trigger privi_guard_movie_plan before insert on public.privi_movie_plans for each row execute function privi_private.guard_movie_plan();
commit;