-- Private completed native-video objects only. Provision bucket through the Storage API
-- with name privi-native-renders, public=false, video/mp4 and measured size limits.
begin;
create function privi_private.can_read_native_video(p_key text) returns boolean
language sql stable security definer set search_path='' as $$
 select privi_private.is_owner() and exists(
 select 1 from public.privi_render_jobs r join privi_private.render_payloads p on p.job_id=r.id
 where r.customer_id=(select auth.uid()) and r.status='completed'
 and p.plan->>'nativeSpeakingVideo'='true' and p.output_key=p_key)
$$;
revoke all on function privi_private.can_read_native_video(text) from public,anon,authenticated;
grant execute on function privi_private.can_read_native_video(text) to authenticated;
create policy "PRIVI read own completed native movies" on storage.objects
 for select to authenticated using(bucket_id='privi-native-renders' and privi_private.can_read_native_video(name));
commit;
