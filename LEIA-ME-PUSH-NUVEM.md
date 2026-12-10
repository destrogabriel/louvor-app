# Louvor APP 1.2.1 — Web Push na nuvem e contraste

Pré-requisito: versão 1.2 publicada, migração 0003 aplicada, chaves VAPID já
configuradas e um aparelho inscrito. Não regenere as chaves VAPID.
A automação nova é opt-in e fica desligada até configurar o Render. O envio
manual e as inscrições existentes continuam válidos. Este guia complementa o
LEIA-ME-PUSH.md da versão 1.2.

## 1. Validar e publicar

Extraia a atualização na raiz de louvor-app. A nova migração 0004 cria somente a
tabela de controle do agendador (lease e cursor), sem alterar inscrições ou
escalas. No terminal com a .venv ativa:

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test notificacoes.test_push notificacoes.test_push_cron --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Faça backup (`python scripts/backup_louvor.py`, confirme BACKUP). Confira o
build do Render antes de publicar: o servidor agora também precisa do pywebpush.
No campo Build Command do serviço web existente, preserve o collectstatic e
migrate e acrescente `-r requirements-push.txt` ao pip:

```
pip install -r requirements.txt -r requirements-push.txt && python manage.py collectstatic --noinput && python manage.py migrate --noinput
```

Se o Build Command atual contiver outras etapas, preserve-as. Não crie outro
serviço pago. Mantenha o Start Command atual. Se a mudança de configuração
iniciar um deploy, aguarde Live. Depois selecione os arquivos:

```powershell
git add notificacoes/models.py notificacoes/migrations/0004_pushcronstate.py notificacoes/push_cron.py notificacoes/push_dispatch.py notificacoes/test_push_cron.py painel/urls.py painel/louvor_service_worker.js painel/static/painel/louvor_profiles.css LEIA-ME-PUSH-NUVEM.md supabase_push_cron.sql
git status
git --no-pager diff --cached --stat
git commit -m "Versao 1.2.1 - Push na nuvem e contraste escuro"
git push origin main
```

Aguarde Live e confira `python manage.py showmigrations notificacoes` (0004
marcada [X] na mesma base). Não rode migrate em paralelo com o deploy.

## 2. Chave exclusiva do agendador

Gere uma chave aleatória, separada das chaves VAPID:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

No Render > Environment, mantenha a chave pública e o push habilitado. Adicione:

- LOUVOR_PUSH_CRON_ENABLED=True
- LOUVOR_PUSH_CRON_TOKEN=valor aleatório do comando acima
- LOUVOR_VAPID_PRIVATE_KEY=chave privada ORIGINAL, a que funcionou no teste
- LOUVOR_VAPID_SUBJECT=mailto:seu-email-de-contato (mesmo valor local)

Não envie chaves ao Git, chat, URL, arquivo SQL ou logs. Salve e aguarde Live.
O token é diferente da chave privada VAPID; o Supabase só precisa do token.
Não use chave service_role, senha do banco nem chave VAPID como token.

## 3. Supabase

Acesse o projeto correto. Em Integrations > Cron, habilite pg_cron. Em Database
> Extensions (ou pela busca do painel), habilite pg_net. Em Vault, crie o segredo
`louvor_push_cron_token` com o MESMO valor de LOUVOR_PUSH_CRON_TOKEN do Render.
Não coloque o valor em consultas salvas no SQL Editor. O Vault guarda o segredo
criptografado; acesso ao banco e à view vault.decrypted_secrets deve ser restrito.
O pg_net usa o segredo em memória/fila durante a requisição: não conceda acesso
à fila net.http_request_queue a papéis de aplicações públicas.

A base Django usa o schema public e a conexão PostgreSQL de backend, não a
Data API pública. Confirme que a conexão do Render é o proprietário das tabelas
(ou um papel de backend com acesso e bypass RLS) antes de executar a proteção
abaixo. A consulta de proprietários não mostra credenciais:

```sql
select tablename, tableowner, rowsecurity
from pg_tables
where schemaname = 'public'
  and tablename in ('notificacoes_pushsubscription', 'notificacoes_pushdelivery', 'notificacoes_pushcronstate');
```

Se o backend usa postgres/proprietário como na configuração atual, proteja as
três tabelas da Data API pública (não altera dados):

```sql
alter table public.notificacoes_pushsubscription enable row level security;
alter table public.notificacoes_pushdelivery enable row level security;
alter table public.notificacoes_pushcronstate enable row level security;
revoke all on table public.notificacoes_pushsubscription,
    public.notificacoes_pushdelivery, public.notificacoes_pushcronstate
    from anon, authenticated;
```

Não execute esse bloco caso exista integração legítima da Data API com essas
tabelas ou se o papel do Django não for o proprietário/bypass RLS: revise antes.
Não exponha chaves de inscrição, tokens ou o estado do agendador publicamente.

## 4. Teste único pela nuvem

Com o Render Live, antes de agendar, rode no SQL Editor somente a seção TESTE
ÚNICO de `supabase_push_cron.sql`. Use a URL atual do Louvor APP; o arquivo usa
https://louvor-app-9u4d.onrender.com/interno/push/disparar/. Se a URL mudou,
substitua as duas ocorrências no SQL. O comando envia avisos reais pendentes,
não um push artificial. Para confirmar no iPhone, prepare uma escala publicada
com aviso ainda não lido ou um compromisso dentro das próximas 24h, para a
própria conta de teste, e não abra Avisos antes do envio.

O retorno do SQL é um request_id (fila HTTP, não confirmação de entrega).
Consulte após a execução (troque 123 pelo ID retornado):

```sql
select id, status_code, timed_out, error_msg, content, created
from net._http_response where id = 123;
```

200 com status completed: o servidor executou e devolveu os contadores. Sent
significa aceito pelo provedor; o aparelho confirma a entrega. Skipped/zero
pode indicar que não há nada novo. 403: confira token e HTTPS. 404: rota não
publicada ou desligada. 503: dependência/chaves/configuração. 502: pelo menos
uma falha; o envio usa o backoff existente. busy_or_recent: outro disparo foi
iniciado nos últimos 90s. Se houver cold start do Render ou timeout, confira
os logs e tente novamente depois de a instância estar ativa. Não reenvie o token
em mensagens de suporte.

## 5. Agendar e acompanhar

Depois do teste real, rode somente a seção AGENDAMENTO do arquivo SQL. O job
`louvor-push-10min` dispara a cada 10 minutos e pode ser substituído com o
mesmo nome (não duplica). A consulta apenas enfileira um POST. O Cron History
mostra o agendamento, não a aceitação HTTP ou entrega no celular. Confira os
logs do Render para a rota `/interno/push/disparar/` e o resultado do teste.
A seção DESATIVAR pausa apenas esse job, sem remover o push manual ou os dados.

Limites: até 25 aparelhos por rodada, com orçamento aproximado de 10s para
iniciar novos envios (um envio em curso pode ultrapassar esse tempo); cursor
persistido para retomar de onde parou. Lease de 90s limita chamadas simultâneas,
e o controle por aparelho mantém deduplicação. Os lembretes e avisos seguem
as mesmas regras da versão 1.2. Não execute o agendador local simultaneamente
como rotina. Não há garantia de entrega ou intervalo exato em indisponibilidades;
falha entre aceite remoto e gravação local pode repetir um aviso. Com mais
aparelhos ou tráfego, monitorar atraso e migrar para um worker dedicado.

A cada 10 minutos, o Render pode ficar ativo quase continuamente: 744h num mês
de 31 dias, de uma franquia compartilhada de 750h do plano gratuito. Outros
serviços, banda, uso de banco e builds também têm limites. Verifique Usage no
Render e Supabase. Não há contratação de serviço neste roteiro nem garantia
absoluta de custo zero se as cotas forem ultrapassadas. O Render pode dormir,
reiniciar ou suspender a instância. A configuração de 10min é inicial; pode
ajustar a frequência conforme a necessidade. Referências oficiais:
https://render.com/docs/free
https://supabase.com/docs/guides/cron
https://supabase.com/docs/guides/cron/quickstart
https://supabase.com/docs/guides/database/vault
https://supabase.com/docs/guides/database/extensions/pg_net

## 6. Tema escuro

Mantém a identidade azul e roxa e o tema claro. Aumenta contraste dos textos
secundários, menu, campos, botões e rótulos. O botão Marcar como lida deixa de
parecer desabilitado; as ações de confirmação e recusa ganham fundos próprios.
Os títulos de push agora são específicos, em vez de repetir Louvor APP. O
service worker precisa ser atualizado pelo navegador ao reabrir o app.
