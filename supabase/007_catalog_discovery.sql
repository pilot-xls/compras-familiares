begin;
-- Guarda o endereço oficial separadamente das ofertas, sem inventar preços.
alter table public.products add column if not exists catalog_url text;
-- Importa referências em lotes, preservando nomes, preços e identificadores existentes.
create or replace function public.discover_pingodoce(p_rows jsonb) returns integer
language plpgsql security invoker set search_path='' as $$
declare r jsonb; n integer:=0;
begin
  if jsonb_typeof(p_rows) is distinct from 'array' or jsonb_array_length(p_rows)>500 then raise exception 'Lote inválido'; end if;
  for r in select value from jsonb_array_elements(p_rows) loop
    if coalesce(r->>'sku','') !~ '^[0-9]+$'
      or coalesce(r->>'name','')=''
      or coalesce(r->>'source_url','') !~ '^https://www\.pingodoce\.pt/home/produtos/[^?#]+\.html$'
      or right(r->>'source_url',length(r->>'sku')+6) <> '-'||(r->>'sku')||'.html'
    then raise exception 'Referência inválida'; end if;
    insert into public.products(source_key,name,catalog_url,is_demo)
      values('pingodoce:'||(r->>'sku'),r->>'name',r->>'source_url',false)
      on conflict(source_key) do update set catalog_url=excluded.catalog_url;
    n:=n+1;
  end loop;
  return n;
end; $$;
revoke all on function public.discover_pingodoce(jsonb) from public,anon,authenticated;
grant execute on function public.discover_pingodoce(jsonb) to service_role;
commit;
