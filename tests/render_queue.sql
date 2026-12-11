\set ON_ERROR_STOP on
-- Isolated disposable PostgreSQL fixture, never run against the live database.
create role anon nologin;
create role authenticated nologin;
create schema auth;
create schema privi_private;
create table auth.users(id uuid primary key);
create function auth.uid() returns uuid language sql stable as $$ select null::uuid $$;
create function privi_private.is_owner() returns boolean language sql stable as $$ select false $$;
create table public.privi_movie_plans(id uuid primary key,customer_id uuid not null,title text not null,duration_minutes integer not null,plan jsonb not null);
create table public.privi_plan_grants(id uuid primary key,customer_id uuid not null,movies_remaining integer not null,valid_until timestamptz,max_minutes integer);
\ir ../database/010_render_jobs.sql
\ir ../supabase/migrations/20261211143223_private_render_worker_queue.sql
do $$
declare customer uuid:=gen_random_uuid(); grant_id uuid:=gen_random_uuid(); draft_id uuid:=gen_random_uuid();
 job uuid; token1 uuid; token2 uuid; token3 uuid; result record; key text;
begin
 insert into auth.users values(customer);
 insert into public.privi_movie_plans values(draft_id,customer,'test film',1,'{"version":2,"story":"test fixture"}');
 insert into public.privi_plan_grants values(grant_id,customer,2,null,3);
 begin
  perform privi_private.reserve_render(gen_random_uuid(),grant_id,draft_id);
  raise exception 'unauthorized reservation accepted';
 exception when others then
  if sqlerrm<>'Draft not owned by customer' then raise;end if;
 end;
 job:=privi_private.reserve_render(customer,grant_id,draft_id);
 if (select movies_remaining from public.privi_plan_grants where id=grant_id)<>1 then raise exception 'allowance not reserved';end if;
 select * into result from privi_private.worker_claim();
 token1:=result.lease_token;
 if result.job_id<>job or result.plan->>'story'<>'test fixture' then raise exception 'claim/snapshot failed';end if;
 if exists(select 1 from privi_private.worker_claim()) then raise exception 'active lease claimed twice';end if;
 if privi_private.worker_heartbeat(job,gen_random_uuid(),20) then raise exception 'wrong lease accepted';end if;
 if not privi_private.worker_heartbeat(job,token1,30) then raise exception 'heartbeat failed';end if;
 update privi_private.render_payloads set lease_until=now()-interval '1 second' where job_id=job;
 select * into result from privi_private.worker_claim();token2:=result.lease_token;
 if token2=token1 then raise exception 'lease not rotated';end if;
 if privi_private.worker_finish(job,token1,'failed',null,'old worker') then raise exception 'stale completion accepted';end if;
 update privi_private.render_payloads set lease_until=now()-interval '1 second' where job_id=job;
 select * into result from privi_private.worker_claim();token3:=result.lease_token;
 if token3=token2 then raise exception 'third lease not rotated';end if;
 update privi_private.render_payloads set lease_until=now()-interval '1 second' where job_id=job;
 if privi_private.worker_reap()<>1 or privi_private.worker_reap()<>0 then raise exception 'reap is not idempotent';end if;
 if (select movies_remaining from public.privi_plan_grants where id=grant_id)<>2 then raise exception 'refund incorrect';end if;
 job:=privi_private.reserve_render(customer,grant_id,draft_id);
 delete from public.privi_movie_plans where id=draft_id;
 select * into result from privi_private.worker_claim();
 if result.plan->>'story'<>'test fixture' then raise exception 'snapshot lost';end if;
 if privi_private.worker_finish(job,result.lease_token,'completed','other/output.mp4',null) then raise exception 'invalid output key accepted';end if;
 key:=customer::text||'/'||job::text||'/'||result.lease_token::text||'.mp4';
 if not privi_private.worker_finish(job,result.lease_token,'completed',key,null) then raise exception 'completion failed';end if;
 if (select status from public.privi_render_jobs where id=job)<>'completed' then raise exception 'status wrong';end if;
 if privi_private.worker_finish(job,result.lease_token,'failed',null,'duplicate') then raise exception 'duplicate finalization accepted';end if;
 if (select movies_remaining from public.privi_plan_grants where id=grant_id)<>1 then raise exception 'completed job was refunded';end if;
 if has_function_privilege('authenticated','privi_private.worker_claim()','execute') or has_function_privilege('anon','privi_private.worker_claim()','execute') then raise exception 'worker exposed to public roles';end if;
 if has_table_privilege('privi_render_worker','privi_private.render_payloads','select') then raise exception 'worker has direct payload table access';end if;
 if has_function_privilege('privi_render_worker','privi_private.reserve_render(uuid,uuid,uuid)','execute') then raise exception 'worker can reserve customer credits';end if;
 raise notice 'PASS: queue reservation, snapshot, lease fencing, recovery, idempotent refund, output ownership, privilege separation';
end $$;
set role privi_render_worker;
select * from privi_private.worker_claim();
reset role;

-- Native speaking-video pilot contract; fixture-only auth and storage tables.
alter table public.privi_movie_plans alter column id set default gen_random_uuid();
alter table public.privi_movie_plans add column genre text not null default 'Horror';
create or replace function auth.uid() returns uuid language sql stable as $$select nullif(current_setting('privi.test_uid',true),'')::uuid$$;
create or replace function privi_private.is_owner() returns boolean language sql stable as $$select current_setting('privi.test_owner',true)='yes'$$;
grant usage on schema auth,privi_private to authenticated;
create schema storage;
create table storage.objects(bucket_id text not null,name text not null);
alter table storage.objects enable row level security;
grant usage on schema storage to authenticated;
grant select on storage.objects to authenticated;
\ir ../database/011_native_speaking_video.sql
\ir ../database/012_native_video_storage.sql
do $$
declare customer uuid:=gen_random_uuid(); g uuid:=gen_random_uuid(); req uuid:=gen_random_uuid();
 p jsonb:='{"version":2,"title":"Speech test","story":"Arjun: Hello","genre":"Horror","length":1,"characters":[{"name":"Arjun","photoPreset":"hd1","referenceAttached":false}],"scenes":[{"text":"Arjun speaks","speaker":"Arjun","voiceLine":"Hello"}]}';
 j uuid; r record; k text;
begin
 insert into auth.users values(customer);
 insert into public.privi_plan_grants values(g,customer,2,null,1);
 perform set_config('privi.test_uid',customer::text,false);
 perform set_config('privi.test_owner','yes',false);
 if privi_private.native_video_status() then raise exception 'pilot enabled by default';end if;
 begin
  perform public.privi_submit_native_video(p,req);
  raise exception 'disabled pilot accepted request';
 exception when others then if sqlerrm<>'Native video pilot is closed' then raise;end if;end;
 update privi_private.native_video_config set enabled=true;
 perform set_config('privi.test_owner','no',false);
 begin
  perform public.privi_submit_native_video(p,req);
  raise exception 'non-owner accepted';
 exception when others then if sqlerrm<>'Native video pilot is closed' then raise;end if;end;
 perform set_config('privi.test_owner','yes',false);
 begin
  perform public.privi_submit_native_video(jsonb_set(p,'{characters,0,photoPreset}','"../../etc/passwd"'),req);
  raise exception 'unsafe reference accepted';
 exception when others then if sqlerrm<>'Approve an HD portrait and dialogue for every speaking shot' then raise;end if;end;
 j:=public.privi_submit_native_video(p,req);
 if public.privi_submit_native_video(p,req)<>j then raise exception 'idempotency failed';end if;
 if (select movies_remaining from public.privi_plan_grants where id=g)<>1 then raise exception 'duplicate charge';end if;
 if exists(select 1 from privi_private.worker_claim()) then raise exception 'legacy worker claimed native job';end if;
 select * into r from privi_private.worker_claim_kind(true);
 if r.job_id is distinct from j or r.plan->>'nativeSpeakingVideo' is distinct from 'true' then raise exception 'native routing failed';end if;
 if public.privi_native_video_result(j) is not null then raise exception 'unfinished movie disclosed';end if;
 k:=customer::text||'/'||j::text||'/'||r.lease_token::text||'.mp4';
 if not privi_private.worker_finish(j,r.lease_token,'completed',k,null) then raise exception 'native finalization failed';end if;
 if public.privi_native_video_result(j) is distinct from k then raise exception 'native result missing';end if;
 if not privi_private.can_read_native_video(k) or privi_private.can_read_native_video(k||'x') then raise exception 'asset ownership failed';end if;
 insert into storage.objects values('privi-native-renders',k),('privi-native-renders',k||'x'),('unrelated',k);
 perform set_config('privi.test_uid',gen_random_uuid()::text,false);
 if public.privi_native_video_result(j) is not null or privi_private.can_read_native_video(k) then raise exception 'cross-user disclosure';end if;
 perform set_config('privi.test_uid',customer::text,false);
 if has_function_privilege('anon','public.privi_submit_native_video(jsonb,uuid)','execute') or has_function_privilege('authenticated','privi_private.worker_claim_kind(boolean)','execute') then raise exception 'unexpected privileges';end if;
 raise notice 'PASS: disabled pilot, founder authorization, reservation idempotency, native worker isolation and private media ownership';
end $$;
set role authenticated;
do $$begin if (select count(*) from storage.objects)<>1 then raise exception 'storage RLS failed';end if;end$$;
reset role;
