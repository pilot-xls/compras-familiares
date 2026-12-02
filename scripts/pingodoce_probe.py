"""Teste de leitura de páginas públicas; não grava no Supabase."""
import json
import os
import re
import time
import urllib.request
import urllib.error
import urllib.robotparser
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import urlsplit
from html.parser import HTMLParser
from pathlib import Path
from decimal import Decimal, InvalidOperation

# Limita a recolha a um pequeno lote e identifica o agente.
BASE = "https://www.pingodoce.pt"
AGENT = "ComprasFamiliaresProbe/0.1"
LIMIT = 20
DELAY = 3
NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
last_request = 0.0

# Aceita exclusivamente os endereços públicos do supermercado.
def allowed_url(url):
    p = urlsplit(url)
    return p.scheme == "https" and p.netloc == "www.pingodoce.pt" and not p.query and not p.fragment

# Não segue redirecionamentos automaticamente nem repete pedidos recusados.
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

opener = urllib.request.build_opener(NoRedirect())

def read(url):
    global last_request
    if not allowed_url(url):
        raise ValueError("Endereço não permitido")
    time.sleep(max(0, DELAY - (time.monotonic() - last_request)))
    last_request = time.monotonic()
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with opener.open(req, timeout=20) as response:
        data = response.read(32_000_001)
        if len(data) > 32_000_000:
            raise ValueError("Resposta demasiado grande")
        return data

# Extrai o preço da secção principal, sem confundir produtos relacionados.
class ProductParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.price = []
        self.unit = []
        self.blocks = []
        self.block = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = set((a.get("class") or "").split())
        ancestors = set().union(*(c for _, c in self.stack))
        if "value" in classes and "sales" in ancestors and "prices-add-to-cart-actions" in ancestors:
            value = a.get("content") or ""
            if re.fullmatch(r"\d+(?:\.\d+)?", value):
                self.price.append(value)
        if tag == "script" and a.get("type") == "application/ld+json":
            self.block = []
        if tag not in {"area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr"}:
            self.stack.append((tag, classes))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag == "script" and self.block is not None:
            self.blocks.append("".join(self.block))
            self.block = None
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self.block is not None:
            self.block.append(data)
        if any("product-unit-measure" in c for _,c in self.stack):
            self.unit.append(data)

# Localiza o objeto Product mesmo quando aparece dentro de um grafo JSON-LD.
def products(obj):
    if isinstance(obj, dict):
        kind = obj.get("@type", [])
        if kind == "Product" or isinstance(kind, list) and "Product" in kind:
            yield obj
        for value in obj.values():
            yield from products(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from products(value)

# Confirma a coerência entre o preço da embalagem e o preço por unidade.
# Sem confirmação, preserva a observação mas não a usa para calcular compras.
def validate_price(raw, unit):
    price = Decimal(str(raw))
    if not price.is_finite() or price <= 0:
        return None, "unconfirmed_zero_or_invalid"
    match = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*(kg|g|l|ml|un)\s*\|\s*(\d+(?:[.,]\d+)?)\s*€/\s*(kg|g|l|ml|un)\s*", unit, re.I)
    if not match:
        return None, "unconfirmed_unit"
    qty, source_unit, rate, target_unit = match.groups()
    scale = {"kg":("mass",Decimal(1000)),"g":("mass",Decimal(1)),"l":("volume",Decimal(1000)),"ml":("volume",Decimal(1)),"un":("count",Decimal(1))}
    family_a, scale_a = scale[source_unit.lower()]
    family_b, scale_b = scale[target_unit.lower()]
    if family_a != family_b:
        return None, "unconfirmed_unit"
    expected = Decimal(qty.replace(",", ".")) * scale_a / scale_b * Decimal(rate.replace(",", "."))
    if abs(expected-price) > Decimal("0.02"):
        return None, "unconfirmed_price_basis"
    return float(price), "consistent_package_price"

def extract(url):
    parser = ProductParser()
    parser.feed(read(url).decode("utf-8", errors="replace"))
    sku = re.search(r"-(\d+)\.html$", urlsplit(url).path).group(1)
    matches = []
    for block in parser.blocks:
        try:
            matches.extend(p for p in products(json.loads(block)) if str(p.get("sku")) == sku)
        except ValueError:
            continue
    if not matches or len(set(parser.price)) != 1:
        raise ValueError("Identidade ou preço não confirmado")
    p = matches[0]
    brand = p.get("brand")
    image = p.get("image")
    unit = " ".join("".join(parser.unit).split())
    price, price_status = validate_price(parser.price[0], unit)
    return {"sku":sku,"name":p.get("name"),"brand":brand.get("name") if isinstance(brand,dict) else brand,
            "image_url":image[0] if isinstance(image,list) and image else image,
            "unit":unit,"observed_price":float(parser.price[0]),"price":price,"price_status":price_status,
            "currency":"EUR","source_url":url,"checked_at":datetime.now(timezone.utc).isoformat()}

def main():
    report = {"products":[],"errors":[],"status":"incomplete"}
    try:
        # Consulta o robots.txt e falha de forma segura se não estiver acessível.
        robots = urllib.robotparser.RobotFileParser()
        robots.parse(read(BASE+"/robots.txt").decode("utf-8").splitlines())
        urls = []
        for n in (0,1):
            url = BASE+f"/home/sitemap_{n}-product.xml"
            if not robots.can_fetch(AGENT,url):
                raise ValueError("Sitemap não permitido pelo robots.txt")
            root = ET.fromstring(read(url))
            for loc in root.findall("s:url/s:loc",NS):
                u = loc.text or ""
                if allowed_url(u) and urlsplit(u).path.startswith("/home/produtos/") and re.search(r"-\d+\.html$",u) and robots.can_fetch(AGENT,u):
                    urls.append(u)
        urls = list(dict.fromkeys(urls))
        report["discovered"] = len(urls)
        # Seleciona uma amostra distribuída pelo catálogo, sem recolha massiva.
        sample = [urls[i*len(urls)//min(LIMIT,len(urls))] for i in range(min(LIMIT,len(urls)))]
        # Permite selecionar lotes consecutivos mediante um índice explícito.
        offset = os.environ.get('CATALOG_OFFSET', '')
        if offset:
            start = int(offset)
            if start < 0 or start >= len(urls):
                raise ValueError('Índice fora do catálogo')
            urls.sort(key=lambda u: (int(re.search(r'-(\d+)\.html$', u).group(1)), u))
            sample = urls[start:start+LIMIT]
            report['offset'] = start
            report['next_offset'] = start + len(sample)
        for url in sample:
            try:
                report["products"].append(extract(url))
            except urllib.error.HTTPError as error:
                report["errors"].append({"url":url,"error":str(error)})
                if error.code in (401,403,429,503):
                    raise RuntimeError("Recolha interrompida por recusa ou limitação do servidor")
            except Exception as error:
                report["errors"].append({"url":url,"error":str(error)})
        report["status"] = "completed" if report["products"] and not report["errors"] else "partial"
    except Exception as error:
        report["errors"].append({"error":str(error)})
    finally:
        # Conta preços utilizáveis separadamente dos produtos encontrados.
        report["validated_prices"] = sum(p["price"] is not None for p in report["products"])
        report["unconfirmed_prices"] = len(report["products"]) - report["validated_prices"]
        # Guarda apenas resultados locais para análise do teste.
        Path("probe-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps({"status":report["status"],"discovered":report.get("discovered"),"success":len(report["products"]),"errors":len(report["errors"])},ensure_ascii=False))
    return 0 if report["status"] == "completed" else 1

if __name__ == "__main__":
    raise SystemExit(main())
, u).group(1)), u))
            sample = urls[start:start+LIMIT]
            report['offset'] = start
            report['next_offset'] = start + len(sample)
        for url in sample:
            try:
                report["products"].append(extract(url))
            except urllib.error.HTTPError as error:
                report["errors"].append({"url":url,"error":str(error)})
                if error.code in (401,403,429,503):
                    raise RuntimeError("Recolha interrompida por recusa ou limitação do servidor")
            except Exception as error:
                report["errors"].append({"url":url,"error":str(error)})
        report["status"] = "completed" if report["products"] and not report["errors"] else "partial"
    except Exception as error:
        report["errors"].append({"error":str(error)})
    finally:
        # Conta preços utilizáveis separadamente dos produtos encontrados.
        report["validated_prices"] = sum(p["price"] is not None for p in report["products"])
        report["unconfirmed_prices"] = len(report["products"]) - report["validated_prices"]
        # Guarda apenas resultados locais para análise do teste.
        Path("probe-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps({"status":report["status"],"discovered":report.get("discovered"),"success":len(report["products"]),"errors":len(report["errors"])},ensure_ascii=False))
    return 0 if report["status"] == "completed" else 1

if __name__ == "__main__":
    raise SystemExit(main())
