import json
import os
import re
import time
import urllib.request
import urllib.error
import urllib.robotparser
from urllib.parse import urlencode, urlsplit
from datetime import datetime, timezone
import pingodoce_probe as probe

BASE = "https://mnynzutigoaazbvsscjb.supabase.co"

# Obtém metadados mesmo quando o preço não pode ser confirmado.
def extract(url):
    parser = probe.ProductParser()
    parser.feed(probe.read(url).decode("utf-8", errors="replace"))
    sku = re.search(r"-(\d+)\.html$", urlsplit(url).path).group(1)
    matches = []
    for block in parser.blocks:
        try:
            matches.extend(p for p in probe.products(json.loads(block)) if str(p.get("sku")) == sku)
        except ValueError:
            continue
    if not matches or not isinstance(matches[0].get("name"), str):
        raise ValueError("Identidade não confirmada")
    p = matches[0]
    brand, image = p.get("brand"), p.get("image")
    if isinstance(brand, dict):
        brand = brand.get("name")
    if isinstance(image, list):
        image = image[0] if image else None
    unit = " ".join("".join(parser.unit).split())
    price, status = None, "unconfirmed_price"
    if len(set(parser.price)) == 1:
        price, status = probe.validate_price(parser.price[0], unit)
    return dict(sku=sku, name=p["name"], brand=brand if isinstance(brand,str) else None,
                image_url=image if isinstance(image,str) and image.startswith("https://static.pingodoce.pt/") else None,
                unit=unit, price=price, price_status=status, currency="EUR",
                source_url=url, checked_at=datetime.now(timezone.utc).isoformat())

# A chave privada fica apenas em memória; nunca é guardada num ficheiro.
class Database:
    def __init__(self,key):
        self.headers={"apikey":key,"Content-Type":"application/json"}
        if not key.startswith("sb_secret_"):
            self.headers["Authorization"]="Bearer "+key
    def request(self,path,params=None,body=None):
        url=BASE+"/rest/v1/"+path
        if params:
            url+="?"+urlencode(params)
        req=urllib.request.Request(url,headers=self.headers,
            data=None if body is None else json.dumps(body).encode(),
            method="GET" if body is None else "POST")
        with probe.opener.open(req,timeout=30) as r:
            raw=r.read()
            return json.loads(raw) if raw else None
    def count(self,status=None):
        params={"select":"id","source_key":"like.pingodoce:*","catalog_url":"not.is.null"}
        if status:
            params["enrichment_status"]="is.null" if status=="pending" else "eq."+status
        req=urllib.request.Request(BASE+"/rest/v1/products?"+urlencode(params),
            headers={**self.headers,"Prefer":"count=exact","Range":"0-0"})
        try:
            with probe.opener.open(req,timeout=30) as r:
                return int(r.headers["Content-Range"].split("/")[-1])
        except urllib.error.HTTPError as e:
            if e.code==416 and e.headers.get("Content-Range","").endswith("/0"):
                return 0
            raise
    def pending(self):
        return self.request("products",{"select":"id,catalog_url,source_key",
            "source_key":"like.pingodoce:*","catalog_url":"not.is.null",
            "enrichment_status":"is.null","order":"id","limit":"50"})
    def save(self,id,row=None,error=None):
        self.request("rpc/complete_pingodoce_enrichment",body={"p_id":id,"p_row":row,"p_error":error})


# Cada tarefa dura no máximo cinco horas; consulta os comandos antes de cada produto.
def main():
    db=Database(os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    def control():
        return db.request("catalog_scan_control",{"id":"eq.1","select":"*"})[0]
    def change(state,message):
        # Não substitui comandos de pausa ou paragem emitidos durante a consulta.
        req=urllib.request.Request(BASE+"/rest/v1/catalog_scan_control?id=eq.1&state=eq.running",
            headers=db.headers,method="PATCH",data=json.dumps({"state":state,"message":message,"updated_at":datetime.now(timezone.utc).isoformat()}).encode())
        with probe.opener.open(req,timeout=30): pass
    def active(c):
        return c["state"]=="running" and c["deadline"] and datetime.fromisoformat(c["deadline"].replace("Z","+00:00"))>datetime.now(timezone.utc)
    limit=time.monotonic()+5*3600
    try:
        c=control()
        if not active(c):
            if c["state"]=="running": change("stopped","Sessão expirada")
            return
        probe.DELAY=c["delay_seconds"]
        robots=urllib.robotparser.RobotFileParser()
        robots.parse(probe.read(probe.BASE+"/robots.txt").decode("utf-8").splitlines())
        probe.DELAY=max(probe.DELAY,robots.crawl_delay(probe.AGENT) or 0)
        consecutive=0
        while time.monotonic()<limit:
            c=control()
            if not active(c):
                if c["state"]=="running": change("stopped","Sessão expirada")
                return
            rows=db.pending()
            if not rows:
                change("completed","Varrimento terminado; verificar casos por rever")
                return
            for p in rows:
                if time.monotonic()>=limit: return
                c=control()
                if not active(c):
                    if c["state"]=="running": change("stopped","Sessão expirada")
                    return
                url=p["catalog_url"]
                if not probe.allowed_url(url) or not robots.can_fetch(probe.AGENT,url):
                    raise RuntimeError("Endereço não permitido")
                try:
                    row=extract(url)
                except (ValueError,urllib.error.HTTPError) as e:
                    if isinstance(e,urllib.error.HTTPError) and e.code not in (404,410): raise
                    db.save(p["id"],error="Página indisponível ou identidade não confirmada")
                    consecutive+=1
                else:
                    db.save(p["id"],row=row)
                    consecutive=0
                print("Gravado:",p["source_key"],flush=True)
                if consecutive>=3: raise RuntimeError("Três páginas consecutivas sem confirmação")
    except Exception as e:
        change("error","Recolha interrompida: "+str(e)[:200])
        raise
if __name__=="__main__":
    main()
