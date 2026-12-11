# Louvor APP 1.7C — Lembretes inteligentes

## Base e escopo

Atualização incremental sobre a 1.7B (mural de avisos). Foram conferidos os arquivos da 1.7B contra o pacote entregue. Não inclui .env, banco, ambiente virtual ou credenciais. Preserve suas alterações locais antes de extrair. A atualização não cria outro serviço de agendamento, não modifica o token e não envia notificações durante a instalação.

## Regras de envio

- **Cultos e ensaios:** mantém o lembrete existente de compromisso nas próximas 24 horas, incluindo outros tipos de eventos publicados. Um por evento e horário em cada aparelho inscrito; a mudança do início do evento permite um novo lembrete.
- **Confirmação pendente:** lembrete adicional nas últimas 6 horas antes de um evento publicado e programado, apenas se houver escalação pendente de resposta. Uma resposta confirmada ou recusada elimina a pendência; a leitura do aviso não confirma presença. Várias funções no mesmo evento compartilham o lembrete.
- **Substituições:** lembrete após 12 horas de espera, somente à liderança autorizada da equipe ou ao administrador global, se o evento ainda for futuro e a escala original continuar válida. Não é enviado ao solicitante. Aprovação, recusa ou cancelamento eliminam a pendência.
- **Comunicados importantes:** lembrete após 24 horas de publicação se o aviso ainda estiver fixado, visível e sem confirmação de leitura. Limite de sete dias desde a publicação; o aparelho deve ter sido inscrito antes da publicação (preserva a política de não reenviar avisos antigos a novos dispositivos).
- Todos os lembretes são opcionais e começam habilitados. A tela Notificações > Preferências e diagnóstico permite desmarcar cada categoria. A configuração é da conta, não apenas do aparelho. As novas escalações, alterações e comunicações imediatas continuam habilitadas; desligue o push no aparelho para suspender tudo. Os avisos na central permanecem acessíveis independentemente das preferências.
- O serviço agrupa avisos e lembretes elegíveis em um único push por aparelho por execução, com mensagens genéricas. O registro de entrega existente evita repetições do mesmo item. Substituições e comunicados extras compartilham um intervalo mínimo de 12 horas; novas notificações e lembretes de evento/confirmacão não são bloqueados por esse intervalo. O registro é por inscrição/aparelho, não por pessoa; uma pessoa com dois aparelhos pode receber em ambos. Ao remover e cadastrar novamente um aparelho, o histórico daquela inscrição é reiniciado.
- Se houver falha temporária, o serviço mantém o mecanismo de nova tentativa de 15 minutos, reconsultando a elegibilidade. Uma pendência resolvida não é enviada novamente; se não restar nada a enviar, a marca de reenvio é limpa. O provedor aceitar o push não significa que o aparelho recebeu ou exibiu a mensagem. Como no sistema anterior, uma falha entre o aceite do provedor e a confirmação no banco pode ocasionar repetição.

## Diagnóstico

Na central de notificações, abra **Preferências e diagnóstico**. Cada pessoa consulta somente o resumo dos próprios aparelhos, itens aceitos pelo serviço push nos últimos sete dias, última data de aceite e reenvios pendentes. O administrador global (`is_superuser`) também consulta o resumo geral de todas as igrejas e o último lote automático concluído: data, aparelhos verificados, aceitos, sem envio, expirados e falhas. Líderes não recebem acesso ao resumo global. Nenhum endpoint, chave, texto privado ou nome de outro usuário é exibido. O total de itens aceitos não é o total de pushes: uma mensagem pode agrupar itens; envios de teste e aparelhos excluídos não entram no total. A configuração do agendador não prova que a execução externa está ativa.

A entrega continua dependente do agendador já configurado (Supabase/Render), inscrições válidas, permissões do aparelho, conectividade e capacidade do lote. A janela de 6 horas/24 horas representa elegibilidade, não um envio garantido em um minuto exato. Não é necessário criar outro job nem instalar Node.js para executar o aplicativo.

## Aplicação e testes (PowerShell)

Confirme que a 1.7B foi aplicada e preserve suas alterações locais. Na raiz do projeto, com o ambiente virtual ativo:

```powershell
git status
Expand-Archive -Path "$HOME\Downloads\louvor-app-atualizacao-1.7C.zip" -DestinationPath . -Force
git diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test notificacoes.test_reminders --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

São 23 novos testes, total esperado de 283 sobre os 260 da 1.7B. Não prossiga caso algum teste falhe. A configuração de testes usa SQLite em memória; os provedores são simulados.

Depois de validar, gere backup, teste sua restauração em uma base separada e confira o plano antes de migrar:

```powershell
python scripts/backup_louvor.py
python manage.py migrate --plan
```

Com a 1.7B já migrada, o plano deve apresentar `notificacoes.0007_reminderpreference_cron_summary`: nova tabela de preferências e dois campos no estado do agendador. A migração habilita RLS na nova tabela em PostgreSQL e revoga acesso direto dos papéis `anon` e `authenticated` quando existentes, além de PUBLIC. Ela não altera permissões das tabelas antigas. Confira as permissões e o RLS das tabelas privadas já existentes, especialmente as introduzidas nas versões 1.7A e 1.7B, no Supabase. O banco configurado no `.env` pode ser o de produção; faça a implantação planejada com backup/restauração validados e sem testar notificações com usuários reais indevidamente.

## Teste manual sugerido

- Em base de teste, entre como integrante, altere as preferências, saia e volte: a seleção deve permanecer. Confirme também que as escolhas não mudam as de outro integrante.
- Em um aparelho de teste inscrito, confira um compromisso publicado e ainda pendente na janela de seis horas; a confirmação deve interromper o lembrete adicional. Confirme que a leitura do aviso não altera a presença.
- Verifique solicitações em aberto e avisos fixados com os limites acima. Confirme leitura/decisão e que não há novo lembrete para a mesma pendência. Não altere datas de produção para testar.
- Abra o diagnóstico como integrante e líder: apenas os próprios aparelhos. Como administrador global, confira o resumo geral e a data do último lote real após deploy, comparando com os logs do Render. Não divulgue tokens, endpoints ou chaves privadas.

## Validação realizada

- Sintaxe Python: aprovada.
- 10 testes de recorrência: aprovados.
- 4 cenários simulados de instalação do PWA: aprovados.
- Os 23 testes de regressão foram preparados, mas a suíte Django e o plano de migração ainda precisam ser executados no ambiente do projeto. As dependências Django não estão disponíveis no ambiente de preparação. O comportamento real no navegador, PostgreSQL, agendador e provedores de push não foi verificado.
- Nenhuma alteração direta no Supabase, GitHub ou Render.
