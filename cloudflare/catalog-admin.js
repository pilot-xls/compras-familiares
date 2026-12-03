// Worker de administração temporário; mantém a recolha diária suspensa.
const BASE="https://mnynzutigoaazbvsscjb.supabase.co";
const ORIGIN="https://pilot-xls.github.io";
const headers={"Access-Control-Allow-Origin":ORIGIN,"Access-Control-Allow-Methods":"POST, OPTIONS","Access-Control-Allow-Headers":"Authorization, Content-Type","Cache-Control":"no-store","Vary":"Origin","Content-Type":"application/json"};
const reply=(status,data)=>new Response(JSON.stringify(data),{status,headers});
async function db(env,path,method="GET",body){
 const key=env.SUPABASE_SERVICE_ROLE_KEY;
 const h={apikey:key,"Content-Type":"application/json",Prefer:"return=representation"};
 if(!key.startsWith("sb_secret_"))h.Authorization="Bearer "+key;
 const r=await fetch(BASE+"/rest/v1/"+path,{method,headers:h,redirect:"manual",body:body===undefined?undefined:JSON.stringify(body)});
 if(!r.ok)throw Error("Supabase HTTP "+r.status);
 return r.json();
}
export default {
 // Suspende a rotina antiga enquanto decorre o varrimento único.
 async scheduled(){console.log("Manutenção diária suspensa durante preparação do catálogo.");},
 async fetch(req,env){
  if(new URL(req.url).pathname!=="/catalog/start")return reply(200,{service:"Gestor de catálogo",version:1});
  if(req.headers.get("Origin")!==ORIGIN)return reply(403,{error:"Origem não autorizada"});
  if(req.method==="OPTIONS")return new Response(null,{status:204,headers});
  if(req.method!=="POST")return reply(405,{error:"Método inválido"});
  let started=false;
  try{
   if(!env.GITHUB_TOKEN||!env.SUPABASE_SERVICE_ROLE_KEY||!env.SUPABASE_PUBLISHABLE_KEY)return reply(503,{error:"Configuração incompleta"});
   // Confirma a identidade e a autorização específica de administrador.
   const auth=req.headers.get("Authorization")||"";
   if(!auth.startsWith("Bearer "))return reply(401,{error:"Sessão necessária"});
   const r=await fetch(BASE+"/auth/v1/user",{headers:{apikey:env.SUPABASE_PUBLISHABLE_KEY,Authorization:auth},redirect:"manual"});
   if(!r.ok)return reply(401,{error:"Sessão inválida"});
   const user=await r.json();
   if(!/^[0-9a-f-]{36}$/i.test(user.id))return reply(403,{error:"Identidade inválida"});
   const admins=await db(env,"catalog_admins?select=user_id&user_id=eq."+user.id);
   if(!admins.length)return reply(403,{error:"Acesso reservado"});
   const b=await req.json();
   if(b.authorized!==true||![1,4,8,24,30].includes(b.hours)||!Number.isInteger(b.delay)||b.delay<5||b.delay>3600)return reply(400,{error:"Configuração inválida"});
   // Atualiza atomicamente apenas um estado que não esteja em execução.
   const state=await db(env,"catalog_scan_control?id=eq.1&state=in.(stopped,paused,error)","PATCH",{state:"running",deadline:new Date(Date.now()+b.hours*3600000).toISOString(),delay_seconds:b.delay,message:"Pedido de varrimento aceite",updated_at:new Date().toISOString()});
   if(!state.length)return reply(409,{error:"Varrimento já iniciado ou concluído"});
   started=true;
   // Solicita o workflow, mantendo o token apenas no servidor.
   const gh=await fetch("https://api.github.com/repos/pilot-xls/compras-familiares/actions/workflows/pingodoce-scan.yml/dispatches",{method:"POST",redirect:"manual",headers:{Authorization:"Bearer "+env.GITHUB_TOKEN,Accept:"application/vnd.github+json","Content-Type":"application/json","User-Agent":"ComprasFamiliares-Catalog"},body:JSON.stringify({ref:"main"})});
   if(!gh.ok)throw Error("GitHub HTTP "+gh.status);
   return reply(200,{ok:true});
  }catch(e){
   if(started){try{await db(env,"catalog_scan_control?id=eq.1&state=eq.running","PATCH",{state:"error",message:"Falha no início: "+e.message});}catch{}}
   return reply(502,{error:"Não foi possível iniciar: "+e.message});
  }
 }
};
