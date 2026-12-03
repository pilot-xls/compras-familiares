// Atualização individual de um produto existente. Não aceita URLs fornecidos pelo cliente.
const BASE = "https://mnynzutigoaazbvsscjb.supabase.co";
const ORIGIN = "https://pilot-xls.github.io";
const HOST = "www.pingodoce.pt";
const cors = {"Access-Control-Allow-Origin": ORIGIN, "Access-Control-Allow-Methods":"POST, OPTIONS", "Access-Control-Allow-Headers":"Authorization, Content-Type", "Vary":"Origin", "Cache-Control":"no-store"};
const reply = (status, data) => new Response(JSON.stringify(data), {status, headers:{...cors,"Content-Type":"application/json"}});
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
// Comunica apenas com o projeto autorizado; nunca segue redirecionamentos.
async function db(env,path,body) {
  const key=env.SUPABASE_SERVICE_ROLE_KEY;
  const headers={apikey:key,"Content-Type":"application/json"};
  if(!key.startsWith("sb_secret_")) headers.Authorization="Bearer "+key;
  const r=await fetch(BASE+"/rest/v1/"+path,{method:body===undefined?"GET":"POST",headers,redirect:"manual",body:body===undefined?undefined:JSON.stringify(body)});
  if(!r.ok) throw Error("Supabase HTTP "+r.status);
  return r.json();
}
// Verifica o robots.txt antes de consultar a página pública. Em caso de dúvida, não recolhe.
async function allowedByRobots(url) {
  const r=await fetch("https://"+HOST+"/robots.txt",{headers:{"User-Agent":"ComprasFamiliaresProbe/0.1"},redirect:"manual"});
  if(!r.ok) return false;
  const groups=[];let group=null,hasRules=false;
  for(const raw of (await r.text()).split(/\r?\n/)){
    const line=raw.split("#")[0].trim(), i=line.indexOf(":");if(i<0)continue;
    const k=line.slice(0,i).trim().toLowerCase(),v=line.slice(i+1).trim();
    if(k==="user-agent"){if(!group||hasRules){group={agents:[],rules:[]};groups.push(group);hasRules=false;}group.agents.push(v.toLowerCase());}
    else if(group&&(k==="allow"||k==="disallow")){hasRules=true;if(v)group.rules.push({allow:k==="allow",v});}
  }
  const specific=groups.filter(g=>g.agents.some(a=>a!=="*"&&"comprasfamiliaresprobe".includes(a)));
  const selected=specific.length?specific:groups.filter(g=>g.agents.includes("*"));
  let best=-1,allowed=true;
  for(const g of selected)for(const rule of g.rules){
    const end=rule.v.endsWith("$"), pattern=end?rule.v.slice(0,-1):rule.v;
    const re=new RegExp("^"+pattern.split("*").map(s=>s.replace(/[.*+?^$(){}|[\]\\]/g,"\\$&")).join(".*")+(end?"$":""));
    if(re.test(url.pathname)&&(pattern.length>best||(pattern.length===best&&rule.allow))){best=pattern.length;allowed=rule.allow;}
  }
  return allowed;
}
// Valida o preço da embalagem contra a informação por unidade.
function validPrice(raw,unit){
  if(!/^\d+(?:\.\d+)?$/.test(raw))return null;
  const p=Number(raw),m=unit.match(/^\s*(\d+(?:[.,]\d+)?)\s*(kg|g|l|ml|un)\s*\|\s*(\d+(?:[.,]\d+)?)\s*€\/\s*(kg|g|l|ml|un)\s*$/i);
  if(!Number.isFinite(p)||p<=0||!m)return null;
  const scales={kg:["mass",1000],g:["mass",1],l:["volume",1000],ml:["volume",1],un:["count",1]};
  const a=scales[m[2].toLowerCase()],b=scales[m[4].toLowerCase()];
  if(a[0]!==b[0])return null;
  return Math.abs(Number(m[1].replace(",","."))*a[1]/b[1]*Number(m[3].replace(",","."))-p)<=0.02000001?p:null;
}
// Procura a identidade estruturada do produto.
function findProduct(o,sku){
  if(!o||typeof o!=="object")return null;
  if((o["@type"]==="Product"||(Array.isArray(o["@type"])&&o["@type"].includes("Product")))&&String(o.sku)===sku)return o;
  for(const v of Object.values(o)){const p=findProduct(v,sku);if(p)return p;}
  return null;
}
export default {
  async fetch(req,env){
    const path=new URL(req.url).pathname;
    if(path!=="/refresh")return reply(200,{service:"Compras Familiares",version:"manual-refresh-1"});
    if(req.headers.get("Origin")!==ORIGIN)return reply(403,{error:"Origem não autorizada"});
    if(req.method==="OPTIONS")return new Response(null,{status:204,headers:cors});
    if(req.method!=="POST")return reply(405,{error:"Método inválido"});
    try {
      if(!env.SUPABASE_SERVICE_ROLE_KEY||!env.SUPABASE_PUBLISHABLE_KEY)return reply(503,{error:"Serviço não configurado"});
      // Valida o token de sessão no Supabase, em vez de confiar no conteúdo local do JWT.
      const auth=req.headers.get("Authorization")||"";
      if(!auth.startsWith("Bearer "))return reply(401,{error:"Inicia sessão"});
      const session=await fetch(BASE+"/auth/v1/user",{headers:{apikey:env.SUPABASE_PUBLISHABLE_KEY,Authorization:auth},redirect:"manual"});
      if(!session.ok)return reply(401,{error:"Sessão inválida"});
      const user=await session.json();
      const body=await req.json(),id=body.product_id;
      if(!uuid.test(String(id))||!uuid.test(String(user.id)))return reply(400,{error:"Produto inválido"});
      // Reserva um pedido de recolha com limitação centralizada na base de dados.
      const reservation=await db(env,"rpc/reserve_price_refresh",{p_user:user.id,p_product:id});
      if(reservation!=="ok")return reply(reservation==="forbidden"?403:reservation==="unsupported"?404:429,{error:reservation});
      const rows=await db(env,"products?id=eq."+id+"&select=id,source_key,catalog_url,offers(source_url,region,stores(name))");
      const row=rows[0],sku=row?.source_key?.match(/^pingodoce:(\d+)$/)?.[1];
      const offer=row?.offers?.find(o=>o.stores?.name==="Pingo Doce"&&o.region==="online-localizacao-nao-confirmada");
      const source=offer?.source_url||row?.catalog_url;
      if(!sku||!source)return reply(404,{error:"Origem não encontrada"});
      const url=new URL(source);
      if(url.origin!=="https://"+HOST||url.search||url.hash||url.username||url.password||!url.pathname.startsWith("/home/produtos/")||!url.pathname.endsWith("-"+sku+".html"))return reply(422,{error:"Origem inválida"});
      if(!await allowedByRobots(url))return reply(403,{error:"Recolha não permitida"});
      // Consulta exclusivamente a página pública conhecida. Não tenta contornar recusas.
      const response=await fetch(url.href,{headers:{"User-Agent":"ComprasFamiliaresProbe/0.1"},redirect:"manual"});
      if(!response.ok)return reply(502,{error:"Supermercado HTTP "+response.status});
      const prices=[],units=[],blocks=[];
      const transform=new HTMLRewriter()
        .on(".prices-add-to-cart-actions .sales .value",{element(e){const v=e.getAttribute("content");if(v!==null)prices.push(v);}})
        .on(".product-unit-measure",{text(t){units.push(t.text);}})
        .on('script[type="application/ld+json"]',{element(){blocks.push("");},text(t){if(blocks.length)blocks[blocks.length-1]+=t.text;}});
      await transform.transform(response).arrayBuffer();
      let product=null;
      for(const block of blocks){try{product=findProduct(JSON.parse(block),sku)||product;}catch{}}
      const unit=units.join("").replace(/\s+/g," ").trim();
      const price=new Set(prices).size===1?validPrice(prices[0],unit):null;
      if(!product||price===null||typeof product.name!=="string")return reply(422,{error:"Preço ou unidade não confirmados"});
      // Reutiliza a função de importação existente e o histórico de preços.
      const brand=typeof product.brand==="object"?product.brand?.name:product.brand;
      const image=Array.isArray(product.image)?product.image[0]:product.image;
      const checked_at=new Date().toISOString();
      const count=await db(env,"rpc/import_pingodoce",{p_rows:[{sku,name:product.name,brand:typeof brand==="string"?brand:null,image_url:typeof image==="string"?image:null,unit,price,price_status:"consistent_package_price",currency:"EUR",source_url:url.href,checked_at}]});
      if(count!==1)throw Error("Importação não confirmada");
      return reply(200,{price,checked_at});
    }catch(error){console.error("Atualização:",error.message);return reply(502,{error:"Não foi possível atualizar o preço"});}
  }
};
