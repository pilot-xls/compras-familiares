# Compras Familiares — versão inicial
PWA estática baseada no protótipo aprovado. Dados fictícios e persistência local. Sem integração com Supabase, autenticação ou sincronização.

## Experimentar
Na pasta do projeto, executar `python -m http.server 8000` para iniciar um servidor local e abrir `http://localhost:8000`. Para instalar no telemóvel, publicar em HTTPS e usar a opção de instalação do navegador.

## GitHub
Criar um repositório, carregar o conteúdo desta pasta e configurar GitHub Pages para publicar a raiz da branch principal. Nunca publicar chaves privadas.

## Supabase
O ficheiro `supabase/schema.sql` é uma migração inicial, ainda não testada num servidor PostgreSQL. Rever antes de aplicar num projeto vazio. A criação de famílias exige backend autorizado. A interface ainda não usa estas tabelas.

## Próximos passos
Implementar autenticação, convites e sincronização; testar as políticas com duas famílias; validar fontes autorizadas de preços e implementar atualização automática. Não apresentar preços fictícios como reais.
