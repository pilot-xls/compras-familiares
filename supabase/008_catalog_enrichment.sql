begin;
-- Guarda o estado por produto, independentemente do preço.
alter table public.products add column if not exists enrichment_status text;
alter table public.products add column if not exists enrichment_checked_at timestamptz;
alter table public.products add column if not exists enrichment_error text;
-- Só o serviço privado pode concluir a observação; grava metadados e preço na mesma transação.
create or replace function public.complete_pingodoce_enrichment(p_id uuid,p_row jsonb,p_error text default null)
returns void language plpgsql security invoker set search_path='' as $$
declare p public.products%rowtype;
begin
 select * into p from public.products where id=p_id for update;
 if not found or p.source_key not like 'pingodoce:%' or p.is_demo then raise exception 'Produto inválido'; end if;
 if p_error is not null then
   update public.products set enrichment_status='review',enrichment_checked_at=now(),enrichment_error=left(p_error,300) where id=p_id;
   return;
 end if;
 if p_row->>'sku' is distinct from split_part(p.source_key,':',2) or p_row->>'source_url' is distinct from p.catalog_url or coalesce(p_row->>'name','')='' then raise exception 'Identidade inválida'; end if;
 if p_row->>'price_status'='consistent_package_price' then
   perform public.import_pingodoce(jsonb_build_array(p_row));
 end if;
 update public.products set name=p_row->>'name',brand=coalesce(nullif(p_row->>'brand',''),brand),
 package_size=coalesce(nullif(split_part(p_row->>'unit','|',1),''),package_size),
 image_url=case when p_row->>'image_url' like 'https://static.pingodoce.pt/%' then p_row->>'image_url' else image_url end,
 enrichment_status=case when p_row->>'price_status'='consistent_package_price' and (p_row->>'image_url' like 'https://static.pingodoce.pt/%' or image_url is not null) then 'done' else 'review' end,
 enrichment_checked_at=now(),enrichment_error=case when p_row->>'price_status' is distinct from 'consistent_package_price' then 'Preço não confirmado' when not coalesce(p_row->>'image_url' like 'https://static.pingodoce.pt/%',false) and image_url is null then 'Fotografia não confirmada' else null end
 where id=p_id;
end; $$;
revoke all on function public.complete_pingodoce_enrichment(uuid,jsonb,text) from public,anon,authenticated;
grant execute on function public.complete_pingodoce_enrichment(uuid,jsonb,text) to service_role;
-- Considera já processados os produtos com fotografia e oferta confirmada.
update public.products p set enrichment_status='done',enrichment_checked_at=now()
where p.enrichment_status is null and p.source_key like 'pingodoce:%' and p.image_url like 'https://static.pingodoce.pt/%'
and exists(select 1 from public.offers o where o.product_id=p.id and o.price>0 and o.region='online-localizacao-nao-confirmada');
commit;
