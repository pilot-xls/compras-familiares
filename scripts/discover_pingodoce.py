"""Importa referências públicas; os nomes derivados do URL são provisórios."""
import json
import os
import re
import urllib.request
import urllib.robotparser
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit, unquote
from pingodoce_probe import BASE, AGENT, NS, read, allowed_url

def main():
    # Confirma as regras de acesso antes de ler os dois sitemaps conhecidos.
    robots = urllib.robotparser.RobotFileParser()
    robots.parse(read(BASE+"/robots.txt").decode("utf-8").splitlines())
    rows = {}
    for n in (0, 1):
        url = BASE+f"/home/sitemap_{n}-product.xml"
        if not robots.can_fetch(AGENT, url):
            raise RuntimeError("Sitemap não autorizado")
        for loc in ET.fromstring(read(url)).findall("s:url/s:loc", NS):
            u = loc.text or ""
            if not allowed_url(u) or not robots.can_fetch(AGENT,u):
                continue
            match = re.fullmatch(r"/home/produtos/(?:[^/]+/)*([^/]+)-(\d+)\.html", urlsplit(u).path)
            if not match:
                continue
            slug, sku = match.groups()
            name = unquote(slug).replace("-", " ").strip()
            if name:
                rows[sku] = {"sku":sku,"name":name[:300],"source_url":u}
    if not rows:
        raise RuntimeError("Nenhuma referência encontrada; nada importado")
    # Grava exclusivamente metadados; não cria ofertas nem preços fictícios.
    key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    base = os.environ["SUPABASE_URL"].rstrip("/")
    headers = {"apikey":key,"Content-Type":"application/json"}
    if not key.startswith("sb_secret_"):
        headers["Authorization"] = "Bearer "+key
    data = list(rows.values())
    count = 0
    for i in range(0,len(data),500):
        batch = data[i:i+500]
        req = urllib.request.Request(base+"/rest/v1/rpc/discover_pingodoce", data=json.dumps({"p_rows":batch}).encode(), headers=headers, method="POST")
        with urllib.request.urlopen(req,timeout=60) as response:
            n = json.load(response)
        if n != len(batch):
            raise RuntimeError("Lote não confirmado")
        count += n
        print(f"Referências processadas: {count}/{len(data)}",flush=True)
    print(f"Total processado: {count}; nomes provisórios, preços por confirmar.")

if __name__ == "__main__":
    main()
