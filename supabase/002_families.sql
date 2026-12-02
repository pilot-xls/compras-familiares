begin;
-- Guarda o administrador e os convites de utilização única.
alter table public.families add column if not exists owner_id uuid references auth.users on delete set null;
create table if not exists public.family_invites (
  token uuid primary key default gen_random_uuid(),
  family_id uuid not null references public.families on delete cascade,
  expires_at timestamptz not null default (now() + interval '24 hours')
);
alter table public.family_invites enable row level security;
revoke all on public.family_invites from public, anon, authenticated;

-- Cria uma família, associa o utilizador autenticado e cria a lista inicial numa transação.
create or replace function public.create_family(p_name text) returns uuid
language plpgsql security definer set search_path = '' as $$
declare v_user uuid := auth.uid(); v_family uuid;
begin
  if v_user is null then raise exception 'Sessão necessária'; end if;
  if p_name is null or char_length(trim(p_name)) not between 1 and 80 then
    raise exception 'Nome inválido';
  end if;
  insert into public.families(name, owner_id) values(trim(p_name), v_user) returning id into v_family;
  insert into public.family_members(family_id,user_id) values(v_family,v_user);
  insert into public.shopping_lists(family_id,name) values(v_family,'Lista de compras');
  return v_family;
end; $$;

-- Só o administrador pode gerar um convite, válido por 24 horas.
create or replace function public.create_family_invite(p_family uuid) returns uuid
language plpgsql security definer set search_path = '' as $$
declare v_token uuid;
begin
  if auth.uid() is null or not exists(select 1 from public.families f where f.id=p_family and f.owner_id=auth.uid()) then
    raise exception 'Sem autorização';
  end if;
  insert into public.family_invites(family_id) values(p_family) returning token into v_token;
  return v_token;
end; $$;

-- Consome atomicamente o convite para impedir reutilização simultânea.
create or replace function public.join_family(p_token uuid) returns uuid
language plpgsql security definer set search_path = '' as $$
declare v_user uuid := auth.uid(); v_family uuid;
begin
  if v_user is null then raise exception 'Sessão necessária'; end if;
  delete from public.family_invites where token=p_token and expires_at>now() returning family_id into v_family;
  if v_family is null then raise exception 'Convite inválido ou expirado'; end if;
  insert into public.family_members(family_id,user_id) values(v_family,v_user) on conflict do nothing;
  return v_family;
end; $$;

-- Retira a execução pública e concede apenas aos utilizadores autenticados.
revoke all on function public.create_family(text), public.create_family_invite(uuid), public.join_family(uuid) from public, anon;
grant execute on function public.create_family(text), public.create_family_invite(uuid), public.join_family(uuid) to authenticated;
commit;
