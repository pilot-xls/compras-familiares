// Liga a lista de demonstração a uma lista familiar autorizada.
export function setupSharedList(client, ui) {
  let user = null, selected = null, channel = null, generation = 0, request = 0, busy = false;
  let choices = [], state = 'A iniciar sessão…';
  // Converte os identificadores locais nos UUIDs fixos dos produtos de teste.
  const uuid = id => typeof id === 'number' ? '00000000-0000-4000-8000-' + String(id).padStart(12,'0') : id;
  const ids = new Map([1,2,3,4,5].map(id => [uuid(id),id]));
  const show = () => ui.render();
  // Nunca guarda a lista partilhada no armazenamento local.
  function clear() { generation++; request++; selected=null; choices=[]; ui.setList([]); if(channel){client.removeChannel(channel);channel=null;} }
  // Lê sempre uma cópia autorizada do servidor, ignorando respostas antigas.
  async function load() {
    if (!selected || !user) return;
    const g=generation, r=++request, id=selected;
    const {data,error}=await client.from('list_items').select('product_id,quantity,purchased').eq('list_id',id);
    if(g!==generation || r!==request) return;
    if(error){state='Erro de leitura: '+error.message;show();return;}
    ui.setList(data.map(x=>({id:ids.get(x.product_id) ?? x.product_id,q:x.quantity,d:x.purchased})));
    state='Lista partilhada · atualizada '+new Date().toLocaleTimeString('pt-PT',{hour:'2-digit',minute:'2-digit'});
    show();
  }
  // Seleciona uma lista, elimina dados da anterior e subscreve alterações.
  async function select(id) {
    if (!choices.some(x=>x.id===id)) return;
    generation++; request++; selected=id; ui.setList([]);
    if(channel) client.removeChannel(channel);
    state='A carregar lista…';show();
    channel=client.channel('list-'+id+'-'+generation).on('postgres_changes',{event:'*',schema:'public',table:'list_items'},()=>{if(selected===id)load().catch(()=>{});}).subscribe(s=>{if(selected===id&&s==='SUBSCRIBED')load().catch(()=>{});});
    await load();
  }
  // Descobre as listas às quais o utilizador tem acesso através de RLS.
  async function discover() {
    if(!user)return;
    const g=generation;
    const {data,error}=await client.from('shopping_lists').select('id,name,families(name)').order('id');
    if(g!==generation)return;
    if(error){state='Erro ao consultar listas: '+error.message;show();return;}
    choices=data;
    if(!choices.length){clear();state='Cria ou adere a uma família no separador Família.';show();return;}
    if(!choices.some(x=>x.id===selected))await select(choices[0].id);else show();
  }
  // Escreve apenas na lista selecionada; não aplica alterações locais antes da confirmação.
  async function mutate(id,delta,toggle=false) {
    if(!user||!selected||busy||!(/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(uuid(id))))return;
    busy=true;const g=generation, listId=selected;
    try {
      let result;
      if(toggle){
        const item=ui.getList().find(x=>x.id===id);if(!item)return;
        result=await client.from('list_items').update({purchased:!item.d}).eq('list_id',listId).eq('product_id',uuid(id));
      }else result=await client.rpc('change_list_quantity',{p_list:listId,p_product:uuid(id),p_delta:delta});
      if(g!==generation)return;
      if(result.error)throw result.error;
      await load();
    }catch(error){if(g===generation){state='Erro ao guardar: '+(error.message||'Sem ligação');show();}}
    finally{busy=false;}
  }
  // Apresenta o seletor e o estado de sincronização sem inserir HTML externo.
  function decorate() {
    const screen=document.getElementById('screen');
    if(!screen||!['Lista de compras','Pesquisar','Comparar preços'].includes(screen.querySelector('h1')?.textContent))return;
    const panel=document.createElement('article');
    const status=document.createElement('small');status.textContent=state+(selected?' · ID '+selected.slice(-8):'');panel.append(status);
    if(choices.length){
      const picker=document.createElement('select');picker.setAttribute('aria-label','Lista familiar');picker.style.cssText='display:block;width:100%;margin-top:8px;padding:8px';
      for(const row of choices){const option=document.createElement('option');option.value=row.id;option.textContent=(row.families?.name||'Família')+' · '+row.name;option.selected=row.id===selected;picker.append(option);}
      picker.onchange=()=>select(picker.value).catch(()=>{});panel.append(picker);
    }
    const refresh=document.createElement('button');refresh.textContent='Atualizar';refresh.style.marginTop='8px';refresh.onclick=async()=>{state='A consultar servidor…';show();try{await discover();await load();}catch(error){state='Erro de atualização: '+error.message;show();}};panel.append(refresh);
    screen.querySelector('h1').after(panel);
    if(!selected)screen.querySelectorAll('button[onclick^="add("],button[onclick^="change("],input[type="checkbox"]').forEach(b=>b.disabled=true);
  }
  // Limpa os dados ao mudar de conta e refaz a consulta fora do callback de autenticação.
  client.auth.onAuthStateChange((_event,session)=>{
    const next=session?.user.id||null;
    if(next===user)return;
    clear();user=next;state=user?'A procurar listas…':'Inicia sessão no separador Família.';show();
    if(user)setTimeout(()=>discover().catch(()=>{}),0);
  });
  // Atualiza periodicamente e ao regressar à aplicação; cobre também perdas de eventos Realtime.
  setInterval(()=>{if(user&&!document.hidden) (selected?load():discover()).catch(()=>{});},15000);
  document.addEventListener('visibilitychange',()=>{if(user&&!document.hidden)discover().then(load).catch(()=>{});});
  return {mutate,decorate,discover};
}
