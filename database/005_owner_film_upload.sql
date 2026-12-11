begin;
create policy "Founder uploads new premium film objects" on storage.objects for insert to authenticated with check (
 bucket_id='privi-premium' and (select privi_private.is_owner()) and
 name ~ '^[0-9a-f-]{36}/[0-9a-f-]{36}[.](mp4|webm)$' and split_part(name,'/',1)=(select auth.uid())::text
);
create function privi_private.publish_film(p_path text,p_title text,p_description text) returns uuid
language plpgsql security definer set search_path='' as $$
declare uid uuid:=(select auth.uid()); result uuid;
begin
 if not privi_private.is_owner() or uid is null then raise exception 'Founder access required';end if;
 if p_path is null or p_path !~ '^[0-9a-f-]{36}/[0-9a-f-]{36}[.](mp4|webm)$' or split_part(p_path,'/',1)<>uid::text then raise exception 'Invalid movie path';end if;
 if p_title is null or char_length(trim(p_title)) not between 1 and 150 or p_description is null or char_length(p_description)>2000 then raise exception 'Invalid title or description';end if;
 if not exists(select 1 from storage.objects where bucket_id='privi-premium' and name=p_path and metadata->>'mimetype' in ('video/mp4','video/webm')) then raise exception 'Movie file missing or invalid';end if;
 insert into public.privi_films(title,description,object_path,genre,published) values(trim(p_title),p_description,p_path,'Horror',false) returning id into result;
 return result;
end;$$;
create function public.privi_register_film(p_path text,p_title text,p_description text) returns uuid
language sql security invoker set search_path='' as $$ select privi_private.publish_film(p_path,p_title,p_description) $$;
create function privi_private.set_film_published(p_id uuid,p_published boolean) returns boolean
language plpgsql security definer set search_path='' as $$
begin
 if not privi_private.is_owner() then raise exception 'Founder access required';end if;
 if p_published is null then raise exception 'Explicit publication decision required';end if;
 update public.privi_films f set published=p_published where f.id=p_id and
 (not p_published or exists(select 1 from storage.objects o where o.bucket_id='privi-premium' and o.name=f.object_path));
 if not found then raise exception 'Movie missing or file unavailable';end if;
 return p_published;
end;$$;
create function public.privi_set_film_published(p_id uuid,p_published boolean) returns boolean
language sql security invoker set search_path='' as $$ select privi_private.set_film_published(p_id,p_published) $$;
revoke all on function privi_private.publish_film(text,text,text),privi_private.set_film_published(uuid,boolean),public.privi_register_film(text,text,text),public.privi_set_film_published(uuid,boolean) from public,anon,authenticated;
grant execute on function privi_private.publish_film(text,text,text),privi_private.set_film_published(uuid,boolean),public.privi_register_film(text,text,text),public.privi_set_film_published(uuid,boolean) to authenticated;
commit;