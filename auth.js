import { showFamilies } from './family.js';
// Apresenta a autenticação sem misturar a conta com os dados locais de demonstração.
export function setupAuth(client) {
  let session = null;
  let message = '';
  let busy = false;
  const redirect = new URL('./', location.href).href;
  // Constrói o formulário com elementos seguros; não injeta dados do utilizador em HTML.
  function show() {
    const screen = document.getElementById('screen');
    if (!screen || screen.querySelector('h1')?.textContent !== 'Família') return;
    if (screen.querySelector('#auth-panel')) return;
    screen.innerHTML = '<h1>Família</h1><article id="auth-panel"><h2 style="font-size:20px">A tua conta</h2><div id="auth-content"></div><p id="auth-message" role="status" class="muted"></p></article><article><b>Lista de demonstração</b><p class="muted">Os produtos e preços são fictícios. As listas familiares são guardadas no Supabase quando a migração de sincronização está instalada.</p></article>';
    const box = screen.querySelector('#auth-content');
    const status = screen.querySelector('#auth-message');
    status.textContent = message;
    if (session) {
      const email = document.createElement('p');
      email.textContent = session.user.email || 'Sessão iniciada';
      box.append(email);
      const logout = document.createElement('button');
      logout.textContent = 'Terminar sessão';
      logout.onclick = () => run(() => client.auth.signOut(), 'Sessão terminada.');
      box.append(logout);
      // Adia a consulta para fora do callback de autenticação do Supabase.
      setTimeout(() => { if (box.isConnected && session) showFamilies(client, box); }, 0);
      return;
    }
    box.innerHTML = '<form id="auth-form"><label for="auth-email">E-mail</label><input id="auth-email" type="email" autocomplete="email" required style="margin:6px 0 14px"><label for="auth-password">Palavra-passe</label><input id="auth-password" type="password" autocomplete="current-password" minlength="8" required style="margin:6px 0 14px"><button type="submit">Iniciar sessão</button> <button type="button" id="auth-register">Criar conta</button></form>';
    const form = box.querySelector('form');
    // Lê as credenciais apenas no momento da ação; nunca as guarda manualmente.
    const credentials = () => ({email:form.querySelector('#auth-email').value.trim(),password:form.querySelector('#auth-password').value});
    form.onsubmit = e => {e.preventDefault();run(() => client.auth.signInWithPassword(credentials()),'Sessão iniciada.');};
    box.querySelector('#auth-register').onclick = () => {
      if (!form.reportValidity()) return;
      run(() => client.auth.signUp({...credentials(),options:{emailRedirectTo:redirect}}),'Pedido de registo enviado. Se necessário, confirma o e-mail para entrar.');
    };
  }
  // Bloqueia pedidos simultâneos e apresenta mensagens sem expor detalhes técnicos.
  async function run(action, success) {
    if (busy) return;
    busy = true;
    const buttons = [...document.querySelectorAll('#auth-panel button')];
    buttons.forEach(b => b.disabled = true);
    try {
      const {error} = await action();
      message = error ? 'Não foi possível concluir. Verifica os dados e tenta novamente.' : success;
    } catch { message = 'Sem ligação ao serviço. Tenta novamente.'; }
    finally {busy = false;buttons.forEach(b => b.disabled = false);refresh();}
  }
  // Atualiza o painel quando a sessão ou a navegação muda.
  function refresh() {document.getElementById('auth-panel')?.remove();show();}
  client.auth.onAuthStateChange((_event, next) => {session = next;refresh();});
  const observer = new MutationObserver(show);
  observer.observe(document.getElementById('screen'),{childList:true});
  show();
}
