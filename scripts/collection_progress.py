"""Gestão do cursor de recolha, com credenciais reservadas ao backend."""
import os
import json
import sys
import urllib.request
from pathlib import Path

# Limita os pedidos ao projeto Supabase configurado.
url = os.environ["SUPABASE_URL"].rstrip("/")
if url != "https://mnynzutigoaazbvsscjb.supabase.co":
    raise SystemExit("Projeto inesperado")
key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
headers = {"apikey": key, "Content-Type": "application/json", "Prefer": "return=representation"}
if not key.startswith("sb_secret_"):
    headers["Authorization"] = "Bearer " + key

# Impede redirecionamentos que possam expor a chave privada.
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def request(method, path, body=None):
    req = urllib.request.Request(url + "/rest/v1/" + path, headers=headers,
        data=None if body is None else json.dumps(body).encode(), method=method)
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=30) as response:
        return json.load(response)

# Lê o cursor antes da recolha e escreve-o apenas depois da importação.
path = "collection_progress?source=eq.pingodoce"
mode = sys.argv[1]
if mode == "read":
    rows = request("GET", path + "&select=next_offset")
    if len(rows) != 1:
        raise SystemExit("Cursor não encontrado")
    cursor = int(rows[0]["next_offset"])
    with open(os.environ["GITHUB_ENV"], "a") as out:
        out.write(f"CATALOG_OFFSET={cursor}\n")
    print(f"Próximo lote: {cursor}")
elif mode == "save":
    report = json.loads(Path("probe-report.json").read_text())
    if report["status"] != "completed" or report["errors"]:
        raise SystemExit("Lote incompleto; cursor preservado")
    old = int(report["offset"])
    total = int(report["discovered"])
    nxt = int(report["next_offset"])
    if not 0 <= old < nxt <= total:
        raise SystemExit("Cursor inválido")
    # Reinicia o ciclo ao terminar o catálogo; protege contra alterações concorrentes.
    from datetime import datetime, timezone
    rows = request("PATCH", path + "&next_offset=eq." + str(old),
        {"next_offset": nxt if nxt < total else 0, "discovered": total,
         "updated_at": datetime.now(timezone.utc).isoformat()})
    if len(rows) != 1:
        raise SystemExit("Cursor alterado por outra execução")
    print("Progresso guardado.")
else:
    raise SystemExit("Modo inválido")
