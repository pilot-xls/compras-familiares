// Apresenta os grupos autorizados pela sessão e pelas políticas RLS.
export async function showFamilies(client, box) {
  const panel = document.createElement('section');
  panel.style.marginTop = '20px';
  box.append(panel);
  const title = document.createElement('h2');
  title.textContent = 'Grupos familiares';
  title.style.fontSize = '20px';
  panel.append(title);
  const groups = document.createElement('div');
  panel.append(groups);
  const status = document.createElement('p');
  status.className = 'muted';
  status.setAttribute('role','status');
  // Executa as operações autorizadas no servidor e impede cliques repetidos.
  let busy = false;
  async function act(fn) {
    if (busy) return;
    busy = true;
    try { await fn(); } catch { status.textContent = 'Não foi possível concluir. Verifica a ligação ou o convite.'; }
    finally { busy = false; }
  }
  // Cria formulários com campos de texto e sem interpolar conteúdo externo em HTML.
  function form(label, caption, fn) {
    const f = document.createElement('form');
    const l = document.createElement('label');
    const input = document.createElement('input');
    const button = document.createElement('button');
    l.textContent = label;
    input.required = true;
    input.maxLength = 80;
    input.style.margin = '6px 0 10px';
    l.append(input);
    button.textContent = caption;
    f.style.marginTop = '14px';
    f.append(l,button);
    f.onsubmit = e => { e.preventDefault(); act(async () => { await fn(input.value.trim()); input.value = ''; }); };
    panel.append(f);
  }
  // Consulta apenas famílias acessíveis ao utilizador autenticado.
  async function load() {
    const {data,error} = await client.from('families').select('id,name,owner_id').order('name');
    if (error) throw error;
    const {data:auth,error:authError} = await client.auth.getUser();
    if (authError) throw authError;
    groups.replaceChildren();
    if (!data.length) groups.textContent = 'Ainda não pertences a uma família.';
    for (const family of data) {
      const row = document.createElement('article');
      const name = document.createElement('b');
      name.textContent = family.name;
      row.append(name);
      if (family.owner_id === auth.user.id) {
        const button = document.createElement('button');
        button.textContent = 'Gerar convite';
        button.style.display = 'block';
        button.style.marginTop = '10px';
        button.onclick = () => act(async () => {
          const {data,error} = await client.rpc('create_family_invite',{p_family:family.id});
          if (error) throw error;
          const code = document.createElement('input');
          code.readOnly = true;
          code.value = data;
          code.setAttribute('aria-label','Código de convite');
          const copy = document.createElement('button');
          copy.textContent = 'Copiar código';
          copy.onclick = async () => { try { await navigator.clipboard.writeText(data); status.textContent = 'Código copiado.'; } catch { code.select(); status.textContent = 'Copia o código manualmente.'; } };
          row.querySelector('.invite')?.remove();
          const block = document.createElement('div');
          block.className = 'invite';
          block.append(code,copy);
          row.append(block);
          status.textContent = 'Convite válido durante 24 horas, para uma utilização.';
        });
        row.append(button);
      }
      groups.append(row);
    }
  }
  form('Nome da nova família','Criar família',async name => {
    const {error} = await client.rpc('create_family',{p_name:name});
    if (error) throw error;
    await load();
    status.textContent = 'Família criada.';
  });
  form('Código de convite','Aderir a família',async token => {
    const {error} = await client.rpc('join_family',{p_token:token});
    if (error) throw error;
    await load();
    status.textContent = 'Aderiste à família.';
  });
  panel.append(status);
  try { await load(); } catch { status.textContent = 'Gestão familiar indisponível. Confirma a migração SQL e a ligação.'; }
}
