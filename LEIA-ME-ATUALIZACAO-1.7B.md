# Louvor APP 1.7B — Mural de avisos

## Base e escopo

Pacote incremental sobre a versão 1.7A (substituições). Os 20 arquivos do pacote 1.7A foram conferidos byte a byte com a base usada. Preserve alterações locais antes de extrair. Não contém banco de dados, `.env`, ambiente virtual nem credenciais. Esta etapa não modifica as regras de substituição, escalação ou lembretes de 24 horas.

## Funcionalidades

- Mural disponível no menu lateral, no menu Mais do celular, na página inicial (até três avisos, fixados primeiro) e na central de notificações.
- Administrador global (`is_superuser`, conforme o sistema atual) publica para uma igreja inteira ou para uma equipe ativa. Líder publica e administra comunicados somente nas equipes ativas que lidera. Integrantes comuns consultam e confirmam leitura, mas não publicam. Igrejas desativadas, equipes desativadas e vínculos removidos não dão acesso.
- Cada publicação tem um título (até 120 caracteres), texto simples (até 4.000), destinatário, autor, data e opção de fixar. A confirmação de leitura é explícita e única por usuário, registrada com data/hora. Ler não altera confirmações de escala.
- Somente a gestão autorizada pode ver a lista de leitores e pendências. A contagem considera o quadro de integrantes ativos no momento da consulta, sem duplicar quem participa de várias equipes. Novos integrantes podem ler comunicados ainda ativos; quem perdeu o vínculo não consegue mais consultá-los. Uma conta administrativa sem vínculo pode consultar o mural, mas não entra no total de integrantes. A gestão do comunicado não dá acesso a pessoas de outras igrejas.
- É possível fixar, desafixar e arquivar. O arquivamento preserva o texto e os registros de leitura, mas retira o comunicado do mural, da central e do envio futuro. A área Arquivados é exclusiva da gestão autorizada. Para preservar a confiabilidade dos recibos, o conteúdo e público não podem ser editados depois da publicação; se houver correção, arquive e publique novamente. O arquivamento não tem opção de desfazer nesta versão.
- Os comunicados não lidos entram no contador existente de notificações e aparecem no filtro correspondente. O serviço de Web Push existente também envia um aviso genérico sobre novos comunicados, sem incluir nomes, títulos ou texto privado, quando a inscrição do dispositivo é anterior à publicação. Avisos antigos continuam visíveis no aplicativo; não são reenviados ao cadastrar um novo dispositivo. O envio depende do agendador, configuração do push e inscrições já existentes; não é imediato nem garantido.

## Aplicação e testes (PowerShell)

Confirme a versão 1.7A, preserve quaisquer mudanças locais e valide a substituição antes de migrar/publicar a 1.7B. Na raiz do projeto, com o ambiente virtual ativado:

```powershell
 git status
 Expand-Archive -Path "$HOME\Downloads\louvor-app-atualizacao-1.7B.zip" -DestinationPath . -Force
 git diff --check
 python manage.py check --settings=config.test_settings
 python manage.py makemigrations --check --dry-run --settings=config.test_settings
 python manage.py test painel.test_announcements --settings=config.test_settings
 python manage.py test --settings=config.test_settings
```

O pacote acrescenta 21 testes aos 239 aprovados na 1.7A (total esperado de 260). Não aplique a migração nem publique se algum teste falhar. O módulo `config.test_settings` utiliza o banco SQLite em memória, não o Supabase.

Depois dos testes, faça um novo backup e verifique o plano:

```powershell
 python scripts/backup_louvor.py
 python manage.py migrate --plan
```

Se 1.7A já tiver sido migrada, o plano deve listar apenas `notificacoes.0006_announcement_announcementread` (criação de Announcement e AnnouncementRead). Caso 1.7A ainda esteja pendente, o plano também deve mostrar suas duas migrações anteriores. Não prossiga com migrações inesperadas. O banco do `.env` pode ser o de produção; use uma base de teste separada, valide a restauração do backup e planeje a janela de implantação antes de aplicar `python manage.py migrate`.

## Validação manual sugerida

Em ambiente de teste, com contas fictícias, crie comunicado para a igreja como administrador; confira que integrantes da mesma igreja o recebem, e os de outra igreja não. Como líder, publique para sua equipe e tente publicar para outra. Verifique os avisos fixados, contador de não lidos, confirmação explícita, lista de leitores da liderança e arquivamento. Teste também o recebimento de push no celular com o serviço existente em funcionamento.

## Validação realizada neste ambiente

- Sintaxe Python e JavaScript: aprovada.
- 10 testes de recorrência: aprovados.
- 4 cenários simulados da instalação PWA: aprovados.
- Suíte Django, migração real e interface no navegador: pendentes. Django e dependências não estão disponíveis neste ambiente; o índice de pacotes não forneceu a versão requisitada. Os 21 testes novos foram preparados, não executados.
- Nenhuma alteração efetuada no Supabase, GitHub ou Render. Os arquivos são entregues para validação local.
