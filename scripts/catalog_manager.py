"""Gestor local do catálogo; Python 3.10+ sem dependências externas."""
import json
import queue
import re
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox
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

# A interface mantém-se disponível enquanto a recolha decorre noutra thread.
class App:
    def __init__(self,root):
        self.root=root
        root.title("Gestor de catálogo — Pingo Doce")
        root.geometry("680x470")
        self.events=queue.Queue()
        self.stop=threading.Event()
        self.pause=threading.Event()
        self.thread=None
        self.key=tk.StringVar()
        self.hours=tk.StringVar(value="8")
        self.delay=tk.StringVar(value="5")
        self.permission=tk.BooleanVar(value=False)
        self.status=tk.StringVar(value="Pronto. Executa primeiro a migração SQL 008.")
        self.stats=tk.StringVar(value="Progresso ainda não consultado.")
        frame=ttk.Frame(root,padding=20);frame.pack(fill="both",expand=True)
        ttk.Label(frame,text="Varrimento inicial do catálogo",font=("TkDefaultFont",17,"bold")).pack(anchor="w")
        ttk.Label(frame,text="Chave privada Supabase (não é guardada)").pack(anchor="w",pady=(15,0))
        ttk.Entry(frame,textvariable=self.key,show="*",width=65).pack(fill="x")
        opts=ttk.Frame(frame);opts.pack(fill="x",pady=12)
        ttk.Label(opts,text="Sessão (horas):").pack(side="left")
        ttk.Entry(opts,textvariable=self.hours,width=5).pack(side="left",padx=5)
        ttk.Label(opts,text="Intervalo autorizado (s):").pack(side="left",padx=5)
        ttk.Entry(opts,textvariable=self.delay,width=5).pack(side="left")
        ttk.Checkbutton(frame,text="Confirmei autorização para recolha integral e a frequência indicada.",
                        variable=self.permission).pack(anchor="w")
        self.progress=ttk.Progressbar(frame,maximum=100);self.progress.pack(fill="x",pady=18)
        ttk.Label(frame,textvariable=self.stats,wraplength=620).pack(anchor="w")
        ttk.Label(frame,textvariable=self.status,wraplength=620).pack(anchor="w",pady=15)
        buttons=ttk.Frame(frame);buttons.pack(fill="x")
        self.start_button=ttk.Button(buttons,text="Iniciar / Retomar sessão",command=self.start)
        self.start_button.pack(side="left")
        ttk.Button(buttons,text="Pausar",command=self.pause_work).pack(side="left",padx=5)
        ttk.Button(buttons,text="Retomar",command=self.resume).pack(side="left",padx=5)
        ttk.Button(buttons,text="Parar",command=self.stop_work).pack(side="left",padx=5)
        ttk.Label(frame,text="Os produtos gravados ficam no Supabase. Os casos por rever não são repetidos automaticamente.",
                  wraplength=620).pack(anchor="w",pady=15)
        root.protocol("WM_DELETE_WINDOW",self.close)
        root.after(100,self.poll)
    def start(self):
        if self.thread and self.thread.is_alive():
            return
        try:
            hours,delay=float(self.hours.get()),float(self.delay.get())
            if not 0<hours<=8 or not 3<=delay<=3600 or not self.key.get().strip():
                raise ValueError()
        except ValueError:
            messagebox.showerror("Configuração","Indica a chave, até 8 horas e um intervalo de pelo menos 3 segundos.")
            return
        if not self.permission.get():
            messagebox.showwarning("Autorização","Confirma primeiro a autorização e a frequência de acesso.")
            return
        self.stop.clear();self.pause.clear()
        key=self.key.get().strip()
        self.start_button.config(state="disabled")
        self.thread=threading.Thread(target=self.run,args=(key,hours,delay),daemon=True)
        self.thread.start()
    def pause_work(self):
        if self.thread and self.thread.is_alive():
            self.pause.set();self.status.set("A pausar após o pedido atual…")
    def resume(self):
        self.pause.clear()
    def stop_work(self):
        self.stop.set();self.pause.clear()
        self.status.set("A parar após guardar o pedido atual…")
    def close(self):
        if self.thread and self.thread.is_alive():
            self.stop_work()
            self.root.after(200,self.close_when_stopped)
        else:
            self.root.destroy()
    def close_when_stopped(self):
        if self.thread and self.thread.is_alive():
            self.root.after(200,self.close_when_stopped)
        else:
            self.root.destroy()
    def poll(self):
        try:
            while True:
                kind,value=self.events.get_nowait()
                if kind=="status":self.status.set(value)
                elif kind=="stats":
                    total,done,review=value
                    self.progress["value"]=100*(done+review)/max(total,1)
                    self.stats.set(f"{done+review} / {total} processados | {done} completos | {review} por rever | {total-done-review} pendentes")
                elif kind=="end":self.start_button.config(state="normal");self.status.set(value)
        except queue.Empty:
            pass
        self.root.after(100,self.poll)
    def run(self,key,hours,delay):
        deadline=time.monotonic()+hours*3600
        send=lambda kind,value:self.events.put((kind,value))
        try:
            db=Database(key)
            total,done,review=db.count(),db.count("done"),db.count("review")
            send("stats",(total,done,review))
            # Verifica robots.txt em cada sessão e respeita um eventual crawl-delay superior.
            probe.DELAY=delay
            robots=urllib.robotparser.RobotFileParser()
            robots.parse(probe.read(probe.BASE+"/robots.txt").decode("utf-8").splitlines())
            probe.DELAY=max(delay,robots.crawl_delay(probe.AGENT) or 0)
            consecutive=0
            while not self.stop.is_set() and time.monotonic()<deadline:
                rows=db.pending()
                if not rows:
                    send("end","Varrimento terminado. Consulta os produtos por rever.")
                    return
                for p in rows:
                    while self.pause.is_set() and not self.stop.is_set() and time.monotonic()<deadline:
                        send("status","Pausado. Progresso guardado.")
                        self.stop.wait(0.5)
                    if self.stop.is_set() or time.monotonic()>=deadline:
                        send("end","Sessão terminada. Podes retomar os produtos pendentes.")
                        return
                    url=p["catalog_url"]
                    if not probe.allowed_url(url) or not robots.can_fetch(probe.AGENT,url):
                        raise RuntimeError("Endereço não permitido; recolha interrompida.")
                    send("status","A consultar "+p["source_key"])
                    # Só marca o produto após confirmação da transação no Supabase.
                    try:
                        row=extract(url)
                    except (ValueError,urllib.error.HTTPError) as e:
                        if isinstance(e,urllib.error.HTTPError) and e.code not in (404,410):
                            raise
                        db.save(p["id"],error="Página indisponível ou identidade não confirmada")
                        review+=1;consecutive+=1
                    else:
                        db.save(p["id"],row=row)
                        if row["price_status"]=="consistent_package_price" and row["image_url"]:
                            done+=1
                        else:
                            review+=1
                        consecutive=0
                    send("stats",(total,done,review))
                    if consecutive>=3:
                        raise RuntimeError("Três páginas consecutivas sem confirmação; verifica a origem antes de retomar.")
                # Reconcilia contagens reais após cada lote.
                total,done,review=db.count(),db.count("done"),db.count("review")
                send("stats",(total,done,review))
            send("end","Sessão terminada. Progresso guardado.")
        except urllib.error.HTTPError as e:
            send("end",f"Recolha interrompida: HTTP {e.code}. Não há repetição automática.")
        except Exception as e:
            send("end","Recolha interrompida: "+str(e)[:250])
if __name__=="__main__":
    root=tk.Tk()
    App(root)
    root.mainloop()
