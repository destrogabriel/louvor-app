# Louvor APP 1.2 - Web Push (piloto)

Este pacote inclui a correção de paginação mobile e a simplificação do cadastro de músicas por igreja. Pressupõe a versão 1.1.5
já instalada. O push fica desligado por padrão. As notificações internas existentes
continuam funcionando. Não é preciso instalar `pywebpush` no serviço web do Render:
a entrega é feita por um comando Django em outro processo.

## 1. Testes e migração

No ambiente virtual local:

```powershell
python -m pip install -r requirements-push.txt
python manage.py check
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test notificacoes.test_push painel.test_library_creation --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Faça um backup atualizado do Supabase antes de publicar. A migração
`notificacoes.0003_pushsubscription_pushdelivery` cria duas tabelas, sem remover
dados. Confirme o deploy e a migração aplicada. Não execute `migrate` às cegas.

## 2. Chaves (uma única vez)

```powershell
python manage.py gerar_chaves_push
```

Guarde as duas chaves em um local privado. Não envie a saída do comando em chats.
Não regenere chaves a cada deploy. A chave pública pode ficar no Render; a privada
fica somente no ambiente que executará o envio. Não inclua a chave privada no Git.

No Render > louvor-app > Environment, depois do deploy da migração:

- `LOUVOR_PUSH_ENABLED=True`
- `LOUVOR_VAPID_PUBLIC_KEY=<valor da chave pública>`

Salve com deploy. No `.env` LOCAL do computador que fará os envios, usando a
mesma base de produção deliberadamente, adicione:

- `LOUVOR_PUSH_ENABLED=True`
- `LOUVOR_VAPID_PUBLIC_KEY=<mesma chave pública>`
- `LOUVOR_VAPID_PRIVATE_KEY=<chave privada correspondente>`
- `LOUVOR_VAPID_SUBJECT=mailto:<e-mail de contato do administrador>`

Não envie o `.env` ou as chaves para terceiros. O comando não altera as escalas.

## 3. Primeiro teste real

No aparelho, entre na conta de teste, abra Avisos/Notificações e clique em
Ativar notificações. Aceite a permissão do sistema. No iPhone, use a versão
instalada na Tela de Início (iOS 16.4 ou superior), não somente a aba Safari.

No computador, confirme que o `.env` aponta para a base onde o aparelho foi
registrado. Execute:

```powershell
python manage.py enviar_push --usuario SEU_USUARIO --simular
python manage.py enviar_push --usuario SEU_USUARIO --teste
```

Troque SEU_USUARIO pelo login (não pelo e-mail). O teste envia a todos os
aparelhos inscritos desse usuário, sem mudar o estado dos avisos internos.
O retorno Aceitos confirma aceitação pelo provedor, não entrega na tela.

## 4. Rotina de envio

Depois de testar, execute `python manage.py enviar_push` no mesmo ambiente. Ele
busca escalações futuras publicadas e não lidas, alterações ainda não lidas
criadas após a inscrição e compromissos nas próximas 24 horas. Cada aparelho
recebe, no máximo, um resumo por execução; os identificadores entregues ficam
registrados para evitar repetições. Rascunhos, escalações recusadas e vínculos
inativos não geram avisos de escala. Falhas transitórias aguardam 15 minutos;
inscrições que retornam 404/410 são removidas. O texto na tela bloqueada é genérico.
Em caso de falha entre o aceite remoto e o commit local pode ocorrer repetição.

Para envio automático, agende o comando externamente, por exemplo no Agendador
de Tarefas do Windows a cada 10 minutos (computador precisa estar ligado, com
internet e ambiente virtual configurado). Não há agendamento incluído neste
pacote. Render Cron Jobs é uma opção separada e pode gerar cobrança. Não use
loop em Gunicorn ou cron dentro do serviço web gratuito.

Cada aparelho é opt-in. A saída da conta revoga a inscrição associada àquela
sessão. A pessoa pode desativar no próprio aparelho; para apagar permissões
antigas, use também as configurações do navegador. O app não acessa contatos.
Provedores aceitos nesta versão: FCM, Mozilla, Apple e endpoints Windows no
formato reconhecido pelo validador. Outros formatos podem exigir adaptação.

## Cadastro de músicas

Na biblioteca, Nova música abre diretamente o cadastro quando o usuário lidera
equipes de uma única igreja. Com mais de uma igreja autorizada, escolhe-se
a igreja. A relação interna com uma equipe autorizada de origem é preservada
para manter a compatibilidade dos registros e as permissões de edição atuais.
Não há migração de músicas e não se alteram as músicas já cadastradas.
