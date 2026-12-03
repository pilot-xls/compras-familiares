begin;
-- Estado único do varrimento, acessível exclusivamente ao administrador indicado.
create table if not exists public.catalog_admins(user_id uuid primary key references auth.users(id) on delete cascade);
create table if not exists public.catalog_scan_control(
 id integer primary key check(id=1), state text not null default 'stopped' check(state in ('stopped','running','paused','completed','error')),
 delay_seconds integer not null default 5 check(delay_seconds between 3 and 3600),
 deadline timestamptz, message text, updated_at timestamptz not null default now()
);
insert into public.catalog_scan_control(id) values(1) on conflict do nothing;
alter table public.catalog_admins enable row level security;
alter table public.catalog_scan_control enable row level security;
revoke all on public.catalog_admins,public.catalog_scan_control from public,anon,authenticated;
grant select,update on public.catalog_scan_control to service_role;
grant select on public.catalog_admins to service_role;
-- Expõe apenas estado e contagens ao administrador autenticado.
create or replace function public.catalog_admin_status() returns jsonb
language plpgsql security definer set search_path='' as $$
declare c public.catalog_scan_control%rowtype; totals jsonb;
begin
 if not exists(select 1 from public.catalog_admins where user_id=auth.uid()) then raise exception 'Acesso reservado'; end if;
 select * into c from public.catalog_scan_control where id=1;
 select jsonb_build_object('total',count(*),'done',count(*) filter(where enrichment_status='done'),'review',count(*) filter(where enrichment_status='review'),'pending',count(*) filter(where enrichment_status is null)) into totals from public.products where source_key like 'pingodoce:%' and catalog_url is not null;
 return to_jsonb(c)||totals;
end; $$;
-- Permite pausar ou parar sem expor chaves privadas no navegador.
create or replace function public.catalog_admin_command(p_action text) returns jsonb
language plpgsql security definer set search_path='' as $$
begin
 if not exists(select 1 from public.catalog_admins where user_id=auth.uid()) then raise exception 'Acesso reservado'; end if;
 if p_action not in ('paused','stopped') then raise exception 'Comando inválido'; end if;
 update public.catalog_scan_control set state=p_action,updated_at=now(),message='Comando do administrador' where id=1 and state='running';
 return public.catalog_admin_status();
end; $$;
revoke all on function public.catalog_admin_status(),public.catalog_admin_command(text) from public,anon,authenticated;
grant execute on function public.catalog_admin_status(),public.catalog_admin_command(text) to authenticated;
commit;
