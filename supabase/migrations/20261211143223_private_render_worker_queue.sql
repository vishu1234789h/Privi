-- Applied after isolated PostgreSQL integration tests; worker provisioning remains disabled.
-- This does not enable customer job submission, payments, or a public worker API.
begin;
do $$ begin
 if not exists (select 1 from pg_roles where rolname='privi_render_worker') then
  create role privi_render_worker nologin;
 end if;
end $$;
grant usage on schema privi_private to privi_render_worker;
create table privi_private.render_payloads(
 job_id uuid primary key references public.privi_render_jobs(id) on delete cascade,
 plan jsonb not null check(jsonb_typeof(plan)='object'),
 attempts integer not null default 0 check(attempts between 0 and 3),
 lease_token uuid,
 lease_until timestamptz,
 output_key text,
 error_code text,
 check((lease_token is null)=(lease_until is null))
);
alter table privi_private.render_payloads enable row level security;
revoke all on privi_private.render_payloads from public,anon,authenticated,privi_render_worker;
create index privi_render_queue_idx on public.privi_render_jobs(created_at,id) where status in ('queued','running');

-- Snapshot the authorized draft in the same transaction as the allowance reservation.
create or replace function privi_private.reserve_render(p_customer uuid,p_grant uuid,p_draft uuid)
returns uuid language plpgsql security invoker set search_path='' as $$
declare d public.privi_movie_plans%rowtype; g public.privi_plan_grants%rowtype; j uuid;
begin
 select * into d from public.privi_movie_plans where id=p_draft and customer_id=p_customer;
 if not found then raise exception 'Draft not owned by customer';end if;
 select * into g from public.privi_plan_grants where id=p_grant and customer_id=p_customer for update;
 if not found or g.movies_remaining<1 or (g.valid_until is not null and g.valid_until<=now()) or g.max_minutes is null or d.duration_minutes>g.max_minutes then
  raise exception 'No eligible movie allowance';
 end if;
 update public.privi_plan_grants set movies_remaining=movies_remaining-1 where id=g.id;
 insert into public.privi_render_jobs(customer_id,grant_id,draft_id,title,duration_minutes)
 values(p_customer,g.id,d.id,d.title,d.duration_minutes) returning id into j;
 insert into privi_private.render_payloads(job_id,plan) values(j,d.plan);
 return j;
end;$$;
revoke all on function privi_private.reserve_render(uuid,uuid,uuid) from public,anon,authenticated,privi_render_worker;

-- A worker may not obtain the underlying tables or call the reservation RPC.
-- Definer functions remain in the non-exposed private schema and use a fixed search path.
create function privi_private.worker_reap() returns integer
language plpgsql security definer set search_path='' as $$
declare j record; n integer:=0;
begin
 for j in select r.id from public.privi_render_jobs r join privi_private.render_payloads p on p.job_id=r.id
 where r.status='running' and p.attempts>=3 and p.lease_until<=now()
 order by r.created_at limit 20 for update of r skip locked
 loop
  if privi_private.finish_render(j.id,'failed') then
   update privi_private.render_payloads set lease_token=null,lease_until=null,error_code='lease_exhausted' where job_id=j.id;
   n:=n+1;
  end if;
 end loop;
 return n;
end;$$;

create function privi_private.worker_claim()
returns table(job_id uuid,lease_token uuid,customer_id uuid,plan jsonb)
language plpgsql security definer set search_path='' as $$
declare candidate record; token uuid:=gen_random_uuid();
begin
 perform privi_private.worker_reap();
 select r.id,r.customer_id as customer,p.plan as snapshot into candidate
 from public.privi_render_jobs r join privi_private.render_payloads p on p.job_id=r.id
 where p.attempts<3 and (r.status='queued' or (r.status='running' and p.lease_until<=now()))
 order by r.created_at,r.id limit 1 for update of r skip locked;
 if not found then return;end if;
 update privi_private.render_payloads p set attempts=p.attempts+1,lease_token=token,lease_until=now()+interval '120 seconds',error_code=null
 where p.job_id=candidate.id;
 update public.privi_render_jobs r set status='running',progress=0 where r.id=candidate.id;
 return query select candidate.id,token,candidate.customer,candidate.snapshot;
end;$$;

create function privi_private.worker_heartbeat(p_job uuid,p_token uuid,p_progress integer) returns boolean
language plpgsql security definer set search_path='' as $$
begin
 if p_progress is null or p_progress<0 or p_progress>99 then return false;end if;
 perform 1 from public.privi_render_jobs where id=p_job and status='running' for update;
 if not found then return false;end if;
 update privi_private.render_payloads set lease_until=now()+interval '120 seconds'
 where job_id=p_job and lease_token=p_token and lease_until>now();
 if not found then return false;end if;
 update public.privi_render_jobs set progress=greatest(progress,p_progress) where id=p_job;
 return true;
end;$$;

create function privi_private.worker_finish(p_job uuid,p_token uuid,p_status text,p_key text default null,p_error text default null)
returns boolean language plpgsql security definer set search_path='' as $$
declare customer uuid; expected text;
begin
 if p_status is null or p_status not in ('completed','failed','cancelled') then return false;end if;
 select customer_id into customer from public.privi_render_jobs where id=p_job and status='running' for update;
 if not found then return false;end if;
 perform 1 from privi_private.render_payloads where job_id=p_job and lease_token=p_token and lease_until>now();
 if not found then return false;end if;
 expected:=customer::text||'/'||p_job::text||'/'||p_token::text||'.mp4';
 if (p_status='completed' and p_key is distinct from expected) or (p_status<>'completed' and p_key is not null) then return false;end if;
 if not privi_private.finish_render(p_job,p_status) then return false;end if;
 update privi_private.render_payloads set lease_token=null,lease_until=null,output_key=p_key,
 error_code=case when p_status='completed' then null else left(coalesce(p_error,'render_failed'),80) end where job_id=p_job;
 return true;
end;$$;

revoke all on function privi_private.worker_reap(),privi_private.worker_claim(),privi_private.worker_heartbeat(uuid,uuid,integer),privi_private.worker_finish(uuid,uuid,text,text,text) from public,anon,authenticated;
grant execute on function privi_private.worker_reap(),privi_private.worker_claim(),privi_private.worker_heartbeat(uuid,uuid,integer),privi_private.worker_finish(uuid,uuid,text,text,text) to privi_render_worker;
commit;
