-- Catálogo de produtos, supermercados e ofertas por região.
create table public.products (id uuid primary key default gen_random_uuid(), ean text unique, name text not null, brand text, package_size text, image_url text);
create table public.stores (id uuid primary key default gen_random_uuid(), name text not null unique);
create table public.offers (id uuid primary key default gen_random_uuid(), product_id uuid not null references public.products, store_id uuid not null references public.stores, region text not null default 'online', price numeric(10,2) not null check(price>=0), regular_price numeric(10,2), source_url text, checked_at timestamptz not null default now(), unique(product_id,store_id,region));
-- Histórico de alterações de preços.
create table public.price_history (id bigint generated always as identity primary key, offer_id uuid not null references public.offers, price numeric(10,2) not null, recorded_at timestamptz not null default now());
create function public.log_price() returns trigger language plpgsql set search_path='' as $$ begin if TG_OP='INSERT' then insert into public.price_history(offer_id,price,recorded_at) values(new.id,new.price,new.checked_at); elsif old.price is distinct from new.price then insert into public.price_history(offer_id,price,recorded_at) values(new.id,new.price,new.checked_at); end if; return new; end; $$;
create trigger offer_history after insert or update on public.offers for each row execute function public.log_price();
-- Famílias, membros e listas privadas.
create table public.families (id uuid primary key default gen_random_uuid(), name text not null);
create table public.family_members (family_id uuid references public.families on delete cascade, user_id uuid references auth.users on delete cascade, primary key(family_id,user_id));
create table public.shopping_lists (id uuid primary key default gen_random_uuid(), family_id uuid not null references public.families on delete cascade, name text not null);
create table public.list_items (id uuid primary key default gen_random_uuid(), list_id uuid not null references public.shopping_lists on delete cascade, product_id uuid not null references public.products, quantity integer not null default 1 check(quantity>0), purchased boolean not null default false, unique(list_id,product_id));
-- Ativa segurança por linha em todas as tabelas.
alter table public.products enable row level security;
alter table public.stores enable row level security;
alter table public.offers enable row level security;
alter table public.price_history enable row level security;
alter table public.families enable row level security;
alter table public.family_members enable row level security;
alter table public.shopping_lists enable row level security;
alter table public.list_items enable row level security;
-- Catálogo disponível apenas para leitura por utilizadores autenticados.
create policy catalog_read on public.products for select to authenticated using(true);
create policy stores_read on public.stores for select to authenticated using(true);
create policy offers_read on public.offers for select to authenticated using(true);
create policy history_read on public.price_history for select to authenticated using(true);
-- Acesso limitado às famílias e listas do próprio utilizador.
create policy membership_read on public.family_members for select to authenticated using(user_id=(select auth.uid()));
create policy family_read on public.families for select to authenticated using(exists(select 1 from public.family_members m where m.family_id=families.id and m.user_id=(select auth.uid())));
create policy lists_access on public.shopping_lists for all to authenticated using(exists(select 1 from public.family_members m where m.family_id=shopping_lists.family_id and m.user_id=(select auth.uid()))) with check(exists(select 1 from public.family_members m where m.family_id=shopping_lists.family_id and m.user_id=(select auth.uid())));
create policy items_access on public.list_items for all to authenticated using(exists(select 1 from public.shopping_lists l where l.id=list_items.list_id)) with check(exists(select 1 from public.shopping_lists l where l.id=list_items.list_id));
-- Criação de famílias e convites reservada ao backend até implementar um fluxo seguro.
