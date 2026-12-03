begin;
-- Regista apenas pedidos de atualização, sem expor dados aos utilizadores.
create table if not exists public.price_refresh_requests (
  id bigint generated always as identity primary key,
  user_id uuid not null,
  product_id uuid not null references public.products(id),
  requested_at timestamptz not null default now()
);
create index if not exists price_refresh_time_idx on public.price_refresh_requests(requested_at);
alter table public.price_refresh_requests enable row level security;
revoke all on public.price_refresh_requests from public, anon, authenticated;
-- Reserva atomicamente uma consulta; limita frequência global e por produto.
create or replace function public.reserve_price_refresh(p_user uuid,p_product uuid)
returns text language plpgsql security definer set search_path='' as $$
begin
  perform pg_catalog.pg_advisory_xact_lock(684221);
  if not exists(select 1 from public.family_members where user_id=p_user) then return 'forbidden'; end if;
  if not exists(select 1 from public.products where id=p_product and is_demo=false and source_key like 'pingodoce:%') then return 'unsupported'; end if;
  delete from public.price_refresh_requests where requested_at<now()-interval '2 days';
  if exists(select 1 from public.price_refresh_requests where product_id=p_product and requested_at>now()-interval '5 minutes') then return 'cooldown'; end if;
  if exists(select 1 from public.price_refresh_requests where requested_at>now()-interval '3 seconds') then return 'busy'; end if;
  if (select count(*) from public.price_refresh_requests where requested_at>now()-interval '24 hours')>=100 then return 'daily_limit'; end if;
  insert into public.price_refresh_requests(user_id,product_id) values(p_user,p_product);
  return 'ok';
end; $$;
revoke all on function public.reserve_price_refresh(uuid,uuid) from public,anon,authenticated;
grant execute on function public.reserve_price_refresh(uuid,uuid) to service_role;
commit;
