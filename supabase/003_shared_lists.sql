begin;
-- Identifica explicitamente os produtos fictícios, sem os confundir com o catálogo real.
alter table public.products add column if not exists is_demo boolean not null default false;
insert into public.products(id,name,package_size,is_demo) values
('00000000-0000-4000-8000-000000000001','Batatas fritas Ruffles Original','170 g',true),
('00000000-0000-4000-8000-000000000002','Leite Mimosa meio-gordo','1 L',true),
('00000000-0000-4000-8000-000000000003','Ovos classe M','6 unidades',true),
('00000000-0000-4000-8000-000000000004','Pão de forma Bimbo','500 g',true),
('00000000-0000-4000-8000-000000000005','Maçã Gala','1 kg',true)
on conflict(id) do nothing;

-- Altera a quantidade de forma atómica; executa com as permissões RLS do utilizador.
create or replace function public.change_list_quantity(p_list uuid,p_product uuid,p_delta integer)
returns void language plpgsql security invoker set search_path='' as $$
begin
  if auth.uid() is null or p_delta is null or p_delta not in (-1,1) then raise exception 'Pedido inválido'; end if;
  if p_delta=1 then
    insert into public.list_items(list_id,product_id,quantity) values(p_list,p_product,1)
    on conflict(list_id,product_id) do update set quantity=public.list_items.quantity+1;
  else
    -- Bloqueia a linha durante a alteração para evitar perder alterações simultâneas.
    perform 1 from public.list_items where list_id=p_list and product_id=p_product for update;
    delete from public.list_items where list_id=p_list and product_id=p_product and quantity=1;
    update public.list_items set quantity=quantity-1 where list_id=p_list and product_id=p_product and quantity>1;
  end if;
end; $$;
revoke all on function public.change_list_quantity(uuid,uuid,integer) from public,anon;
grant execute on function public.change_list_quantity(uuid,uuid,integer) to authenticated;

-- Publica alterações da lista no Realtime, mantendo as políticas RLS.
do $$ begin
  if not exists(select 1 from pg_publication_tables where pubname='supabase_realtime' and schemaname='public' and tablename='list_items') then
    alter publication supabase_realtime add table public.list_items;
  end if;
end $$;
commit;
