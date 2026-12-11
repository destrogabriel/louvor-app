# Louvor APP 1.7 - Etapa 1: substituições

## Base

Pacote incremental criado sobre o ZIP `louvor-app-atual.zip` e a atualização 1.6 entregue anteriormente. Não contém `.env`, banco, credenciais ou configurações de produção. Não aplique por cima de alterações locais não revisadas.

## Funcionamento

- O integrante solicita uma substituição em **Minhas escalas**, para uma função confirmada de evento futuro, programado e publicado.
- O pedido fica em aberto, com uma observação opcional de até 300 caracteres. A escala original continua confirmada enquanto não houver aprovação. Se o integrante não puder comparecer, pode recusar a escala; isso cancela o pedido pendente.
- Os líderes da equipe original recebem aviso pela central de notificações; o administrador também pode analisar os pedidos das equipes ativas. O painel inicial dos gestores e a tela de escalas oferecem acesso à fila de solicitações.
- O líder escolhe um substituto da mesma equipe, com vínculo/usuário/função ativos, habilitação na mesma função e sem indisponibilidade registrada, conflito de horário ou conflito de função. A seleção é revalidada no servidor durante a aprovação. Uma solicitação por escalação pode ficar pendente por vez.
- A aprovação remove apenas a escalação original e cria uma nova escalação pendente, sem copiar observações privadas. O substituto confirma a própria participação. O pedido aprovado preserva evento, equipe, função, solicitante, substituto, responsável pela decisão e datas; a escalação original não fica na grade. As demais funções do solicitante não são alteradas.
- Recusar/cancelar mantém a escalação original. A exclusão da escalação ou cancelamento do evento impede a aprovação; pedidos obsoletos ficam no histórico. A recusa da própria escala também fecha o pedido.
- A observação é visível somente ao solicitante e à gestão autorizada da equipe. O aviso push não inclui o motivo. A entrega push depende do serviço e dispositivo já configurados. O novo substituto recebe o aviso normal de nova escala.
- O lembrete de compromissos nas próximas 24 horas já existia na versão anterior; não foi alterado. Mural de avisos e novas regras de lembretes serão etapas separadas.

## Aplicar localmente

1. Confira `git status` e preserve alterações locais. Baixe o ZIP incremental. Na raiz do projeto:

```powershell
Expand-Archive -Path "$HOME\Downloads\louvor-app-atualizacao-1.7A.zip" -DestinationPath . -Force
git diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test painel.test_substitutions --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

**Não aplique as migrações nem publique se algum teste falhar.** O ambiente de testes utiliza SQLite em memória e não consulta o Supabase. O conjunto original tinha 222 testes; este pacote acrescenta 17 testes de substituição. Confirme o resultado real.

2. Depois de validar os testes, faça novo backup (`python scripts/backup_louvor.py`) e confira o banco de origem. A leitura do backup não substitui um teste de restauração em banco separado. Verifique o plano com `python manage.py migrate --plan`; são esperadas as migrações `escalas.0006_substitutionrequest` e `notificacoes.0005_alter_eventupdatenotice_kind` (assumindo que a versão 1.6 foi migrada). A aplicação no Supabase e a publicação exigem validação prévia e uma janela de manutenção adequada.

3. Após aplicar em ambiente de teste, use contas e eventos fictícios: confirmar escala, solicitar troca, testar líder da equipe, escolher substituto, confirmar que o original saiu e o substituto ficou pendente, confirmar como substituto, verificar notificações e histórico. Teste também rejeição, cancelamento, candidato indisponível e líder de outra equipe.

## Validação realizada neste ambiente

- Análise sintática de todos os arquivos Python: aprovada.
- 10 testes unitários de recorrência: aprovados.
- 4 cenários simulados do PWA em Node: aprovados.
- Django e dependências indisponíveis neste ambiente, instalação via pip não conseguiu obter pacotes. Migrações, templates Django e novos testes precisam ser executados no ambiente virtual do projeto. Nenhuma conexão ou alteração no Supabase ou no Render foi realizada.
