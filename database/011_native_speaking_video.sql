-- Founder-only native speaking-video pilot, disabled by default.
begin;
create table privi_private.native_video_config(singleton boolean primary key default true check(singleton), enabled boolean not null default false);
insert into privi_private.native_video_config(singleton,enabled) values(true,false);
alter table privi_private.native_video_config enable row level security;
revoke all on privi_private.native_video_config from public,anon,authenticated,privi_render_worker;
create table privi_private.native_video_requests(
 customer_id uuid not null references auth.users(id) on delete cascade,
 request_id uuid not null, job_id uuid not null references public.privi_render_jobs(id) on delete cascade,
 primary key(customer_id,request_id));
alter table privi_private.native_video_requests enable row level security;
revoke all on privi_private.native_video_requests from public,anon,authenticated,privi_render_worker;
create function privi_private.native_video_status() returns boolean language sql stable security definer set search_path='' as $$
 select privi_private.is_owner() and coalesce((select enabled from privi_private.native_video_config where singleton),false)
$$;
create function privi_private.submit_native_video(p_draft uuid,p_request uuid) returns uuid
language plpgsql security definer set search_path='' as $$
declare uid uuid:=(select auth.uid()); j uuid; g uuid; d public.privi_movie_plans%rowtype; s jsonb;
begin
 if uid is null or not privi_private.native_video_status() then raise exception 'Native video pilot is closed';end if;
 if p_draft is null or p_request is null then raise exception 'Invalid request';end if;
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(uid::text,35));
 select job_id into j from privi_private.native_video_requests where customer_id=uid and request_id=p_request;
 if found then return j;end if;
 if exists(select 1 from public.privi_render_jobs where customer_id=uid and status in ('queued','running')) then raise exception 'One render at a time';end if;
 select * into d from public.privi_movie_plans where id=p_draft and customer_id=uid;
 if not found then raise exception 'Draft unavailable';end if;
 if d.duration_minutes<>1 or d.plan->>'version'<>'2' or jsonb_typeof(d.plan->'scenes') is distinct from 'array' then raise exception 'Invalid pilot plan';end if;
 if jsonb_array_length(d.plan->'scenes') not between 1 and 6 then raise exception 'Select one to six speaking shots';end if;
 if jsonb_typeof(d.plan->'characters') is distinct from 'array' then raise exception 'Invalid cast';end if;
 if jsonb_array_length(d.plan->'characters') not between 1 and 20 then raise exception 'Invalid cast';end if;
 for s in select value from jsonb_array_elements(d.plan->'scenes') loop
  if jsonb_typeof(s) is distinct from 'object' or coalesce(char_length(btrim(s->>'voiceLine')),0) not between 1 and 160
    or (select count(*) from jsonb_array_elements(d.plan->'characters') c where c->>'name'=s->>'speaker')<>1
    or not exists(select 1 from jsonb_array_elements(d.plan->'characters') c where c->>'name'=s->>'speaker' and c->>'photoPreset' ~ '^hd[1-8]$' and coalesce(c->>'referenceAttached','false')='false')
  then raise exception 'Approve an HD portrait and dialogue for every speaking shot';end if;
 end loop;
 select id into g from public.privi_plan_grants where customer_id=uid and movies_remaining>0 and max_minutes>=1 and (valid_until is null or valid_until>now()) order by id limit 1;
 if not found then raise exception 'No authorized render allowance';end if;
 j:=privi_private.reserve_render(uid,g,d.id);
 update privi_private.render_payloads set plan=jsonb_set(plan,'{nativeSpeakingVideo}','true'::jsonb) where job_id=j;
 insert into privi_private.native_video_requests values(uid,p_request,j);
 return j;
end;$$;
create function privi_private.native_video_result(p_job uuid) returns text
language sql stable security definer set search_path='' as $$
 select p.output_key from public.privi_render_jobs r join privi_private.render_payloads p on p.job_id=r.id
 where r.id=p_job and r.customer_id=(select auth.uid()) and r.status='completed' and p.plan->>'nativeSpeakingVideo'='true' and privi_private.is_owner()
$$;
create function public.privi_native_video_status() returns boolean language sql stable security invoker set search_path='' as $$select privi_private.native_video_status()$$;
create function public.privi_submit_native_video(p_draft uuid,p_request uuid) returns uuid language sql security invoker set search_path='' as $$select privi_private.submit_native_video(p_draft,p_request)$$;
create function public.privi_native_video_result(p_job uuid) returns text language sql stable security invoker set search_path='' as $$select privi_private.native_video_result(p_job)$$;
revoke all on function privi_private.native_video_status(),privi_private.submit_native_video(uuid,uuid),privi_private.native_video_result(uuid),public.privi_native_video_status(),public.privi_submit_native_video(uuid,uuid),public.privi_native_video_result(uuid) from public,anon,authenticated;
grant execute on function privi_private.native_video_status(),privi_private.submit_native_video(uuid,uuid),privi_private.native_video_result(uuid),public.privi_native_video_status(),public.privi_submit_native_video(uuid,uuid),public.privi_native_video_result(uuid) to authenticated;
commit;
