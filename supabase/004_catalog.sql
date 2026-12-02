begin;
-- Identifica cada produto pela referência da origem, sem presumir equivalência entre lojas.
alter table public.products add column if not exists source_key text unique;
-- Permite apenas ao serviço de recolha importar observações validadas.
create or replace function public.import_pingodoce(p_rows jsonb) returns integer
language plpgsql security invoker set search_path='' as $$
declare r jsonb; sid uuid; pid uuid; n integer:=0; v_price numeric; v_checked timestamptz;
begin
  if jsonb_typeof(p_rows) is distinct from 'array' or jsonb_array_length(p_rows)>20 then raise exception 'Lote inválido'; end if;
  insert into public.stores(name) values('Pingo Doce') on conflict(name) do update set name=excluded.name returning id into sid;
  for r in select value from jsonb_array_elements(p_rows) loop
    -- Rejeita preços não confirmados, referências inválidas e origens externas.
    if r->>'price_status' is distinct from 'consistent_package_price' or r->>'currency' is distinct from 'EUR'
      or coalesce(r->>'sku','') !~ '^[0-9]+$' or coalesce(r->>'name','')='' 
      or coalesce(r->>'source_url','') !~ '^https://www\.pingodoce\.pt/home/produtos/[^?#]+\.html$'
      or right(r->>'source_url',length(r->>'sku')+6) <> '-'||(r->>'sku')||'.html'
    then raise exception 'Produto inválido'; end if;
    v_price := (r->>'price')::numeric;
    v_checked := (r->>'checked_at')::timestamptz;
    if v_price is null or not (v_price>0 and v_price<1000000) or v_checked is null or v_checked>now()+interval '5 minutes' then raise exception 'Observação inválida'; end if;
    -- Mantém os identificadores existentes e não altera produtos de demonstração.
    insert into public.products(source_key,name,brand,package_size,image_url,is_demo)
      values('pingodoce:'||(r->>'sku'),r->>'name',r->>'brand',split_part(r->>'unit','|',1),r->>'image_url',false)
      on conflict(source_key) do update set name=excluded.name,brand=excluded.brand,package_size=excluded.package_size,image_url=excluded.image_url
      returning id into pid;
    -- Não substitui preços recentes por observações mais antigas; o trigger guarda alterações.
    insert into public.offers(product_id,store_id,region,price,source_url,checked_at)
      values(pid,sid,'online-localizacao-nao-confirmada',v_price,r->>'source_url',v_checked)
      on conflict(product_id,store_id,region) do update set price=excluded.price,source_url=excluded.source_url,checked_at=excluded.checked_at
      where public.offers.checked_at<=excluded.checked_at;
    n:=n+1;
  end loop;
  return n;
end; $$;
-- Restringe a função de importação ao serviço de backend.
revoke all on function public.import_pingodoce(jsonb) from public,anon,authenticated;
grant execute on function public.import_pingodoce(jsonb) to service_role;
commit;
