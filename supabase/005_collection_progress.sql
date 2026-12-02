begin;
-- Estado privado do motor de recolha, separado das listas familiares.
create table if not exists public.collection_progress (
  source text primary key,
  next_offset integer not null default 0 check(next_offset>=0),
  discovered integer not null default 0 check(discovered>=0),
  updated_at timestamptz not null default now()
);
alter table public.collection_progress enable row level security;
revoke all on public.collection_progress from public, anon, authenticated;
grant select,insert,update on public.collection_progress to service_role;
insert into public.collection_progress(source) values('pingodoce') on conflict do nothing;
commit;
