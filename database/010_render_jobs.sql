begin;
create table public.privi_render_jobs(
 id uuid primary key default gen_random_uuid(),
 customer_id uuid not null references auth.users(id) on delete restrict,
 grant_id uuid not null references public.privi_plan_grants(id) on delete restrict,
 draft_id uuid references public.privi_movie_plans(id) on delete set null,
 title text not null, duration_minutes integer not null check(duration_minutes between 1 and 30),
 status text not null default 'queued' check(status in ('queued','running','completed','failed','cancelled')),
 progress integer not null default 0 check(progress between 0 and 100),
 created_at timestamptz not null default now(), finished_at timestamptz,
 refunded boolean not null default false,
 check(not refunded or status in ('failed','cancelled'))
);
alter table public.privi_render_jobs enable row level security;
revoke all on public.privi_render_jobs from public,anon,authenticated;
grant select on public.privi_render_jobs to authenticated;
create policy "Own generation history" on public.privi_render_jobs for select to authenticated using(customer_id=(select auth.uid()) or (select privi_private.is_owner()));
create index privi_render_jobs_customer_idx on public.privi_render_jobs(customer_id,created_at desc);
create function privi_private.reserve_render(p_customer uuid,p_grant uuid,p_draft uuid) returns uuid language plpgsql security invoker set search_path='' as $$
declare d public.privi_movie_plans%rowtype; g public.privi_plan_grants%rowtype; j uuid;
begin
 select * into d from public.privi_movie_plans where id=p_draft and customer_id=p_customer;
 if not found then raise exception 'Draft not owned by customer';end if;
 select * into g from public.privi_plan_grants where id=p_grant and customer_id=p_customer for update;
 if not found or g.movies_remaining<1 or (g.valid_until is not null and g.valid_until<=now()) or g.max_minutes is null or d.duration_minutes>g.max_minutes then raise exception 'No eligible movie allowance';end if;
 update public.privi_plan_grants set movies_remaining=movies_remaining-1 where id=g.id;
 insert into public.privi_render_jobs(customer_id,grant_id,draft_id,title,duration_minutes) values(p_customer,g.id,d.id,d.title,d.duration_minutes) returning id into j;
 return j;
end;$$;
create function privi_private.finish_render(p_job uuid,p_status text) returns boolean language plpgsql security invoker set search_path='' as $$
declare j public.privi_render_jobs%rowtype;
begin
 if p_status is null or p_status not in ('completed','failed','cancelled') then raise exception 'Invalid final status';end if;
 select * into j from public.privi_render_jobs where id=p_job and status in ('queued','running') for update;
 if not found then return false;end if;
 if p_status='completed' and j.status<>'running' then raise exception 'Render has not started';end if;
 update public.privi_render_jobs set status=p_status,finished_at=now(),progress=case when p_status='completed' then 100 else progress end,refunded=(p_status in ('failed','cancelled')) where id=j.id;
 if p_status in ('failed','cancelled') then update public.privi_plan_grants set movies_remaining=movies_remaining+1 where id=j.grant_id;end if;
 return true;
end;$$;
revoke all on function privi_private.reserve_render(uuid,uuid,uuid),privi_private.finish_render(uuid,text) from public,anon,authenticated;
-- Renderer and customer job submission deliberately not enabled.
commit;