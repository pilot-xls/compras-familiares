"""Importa apenas observações validadas do relatório experimental."""
import json
import os
import urllib.request
from pathlib import Path

# Obtém as credenciais exclusivamente das variáveis de ambiente.
url = os.environ["SUPABASE_URL"].rstrip("/")
key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
if url != "https://mnynzutigoaazbvsscjb.supabase.co":
    raise SystemExit("Endereço Supabase inesperado")

# Não importa relatórios incompletos nem preços não confirmados.
report = json.loads(Path("probe-report.json").read_text(encoding="utf-8"))
if report["status"] != "completed" or report["errors"]:
    raise SystemExit("Relatório incompleto")
rows = [p for p in report["products"] if p.get("price_status") == "consistent_package_price" and isinstance(p.get("price"), (int,float)) and p["price"] > 0]
if len(rows) > 20:
    raise SystemExit("Lote inválido")
# Um lote sem preços válidos não deve bloquear todo o catálogo.
if not rows:
    print("Nenhum preço validado; preços anteriores preservados.")
    raise SystemExit(0)

# Envia o lote para a função SQL restrita ao backend.
headers = {"apikey":key,"Content-Type":"application/json"}
# A chave legada JWT necessita também do cabeçalho Authorization.
if not key.startswith("sb_secret_"):
    headers["Authorization"] = "Bearer " + key
request = urllib.request.Request(url+"/rest/v1/rpc/import_pingodoce",data=json.dumps({"p_rows":rows},allow_nan=False).encode(),headers=headers,method="POST")
# Não segue redirecionamentos que possam expor credenciais.
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None
try:
    with urllib.request.build_opener(NoRedirect()).open(request,timeout=30) as response:
        count = json.load(response)
    if count != len(rows):
        raise SystemExit("Número de produtos importados inesperado")
    print(f"Importados {count} produtos validados.")
except urllib.error.HTTPError as error:
    print(f"Importação recusada: HTTP {error.code}")
    raise SystemExit(1)
