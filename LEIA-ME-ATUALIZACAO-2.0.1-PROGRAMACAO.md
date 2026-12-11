# Louvor APP 2.0.1 - Rodízio, líderes e programação regular

Pacote cumulativo sobre a versão 2.0 Beta: inclui o ajuste do diagnóstico administrativo e a atualização 2.0.1 anterior. Pode ser aplicado mesmo se a versão 2.0.1 já tiver sido extraída. Não substitui .env, banco de dados ou dependências. Preserve alterações locais próprias antes de extrair.

## Validar e migrar

No PowerShell, dentro de louvor-app, com o ambiente virtual ativo:

```powershell
git status
git --no-pager diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Esperado: 425 testes se a base for a 2.0 Beta com 389 testes. Os 25 testes isolados de calendário, rodízio, combinação e recorrência passaram. Django não está disponível no ambiente que preparou este pacote. A suíte completa deve passar antes da migração.

```powershell
python scripts/backup_louvor.py
python manage.py migrate --plan
```

Migrações novas esperadas (se ainda não aplicadas): escalas.0007_weeklyrotation e escalas.0008_event_regular_program. Somente após validar o plano e o backup, execute `python manage.py migrate`, `python manage.py check` e `python manage.py migrate --check`.

## Configurar e usar

1. Como administrador, em Gerenciar integrantes, edite o vínculo de cada líder e escolha nível de acesso Líder na equipe correspondente. Uma pessoa pode liderar mais de uma equipe; não precisa virar administrador global.
2. Em Administração > Regras de escala, configure Louvor, Base X e Base Y, a segunda-feira inicial, a primeira base e as funções. A tela mostra os líderes ativos de cada equipe. As regras globais continuam exclusivas do ADM.
3. Antes de criar programação, se desejar limpar testes, abra Agenda > Gerar programação regular > Limpar rascunhos de teste. Selecione explicitamente os rascunhos de teste e digite EXCLUIR. Somente rascunhos não gerados pela rotina, sem histórico de publicação/participação/substituição, são elegíveis. Eventos publicados não serão excluídos: use o fluxo de cancelamento individual quando apropriado. Não houve acesso nem alteração no Supabase durante o desenvolvimento.
4. Agenda > Gerar programação regular: selecione o mês, revise os horários e confirme a prévia. Os cultos são criados em rascunho, sem escalações automáticas. Eventos já existentes na programação ou coincidentes são preservados; horários modificados em cultos já gerados não são recriados. Horários padrão podem ser alterados no formulário para o lote; não são configurações persistentes globais.
5. Agenda > Montar escalas do mês > Montar por rodízio: líderes das equipes do rodízio podem consultar e aplicar sugestões exclusivamente das equipes que lideram. O ADM pode montar todas. Formações incorretas de rascunhos existentes continuam exigindo revisão do ADM. O algoritmo considera as duas equipes e conflitos no mesmo dia para não sugerir a mesma pessoa para base e louvor. A publicação permanece manual.
6. Sexta: Culto de Ensino da Palavra, 19h-21h, base da semana. Domingo EBD: 9h-11h30, ensaio às 8h, Louvor + base. Domingo Culto de Louvor e Adoração: 18h-20h, ensaio às 17h, Louvor + base. Santa Ceia destacada na terceira sexta e no culto noturno do primeiro domingo; a EBD é mantida. Sábados, ensaios gerais e congressos continuam manuais; o formulário sugere ensaio uma hora antes para novos cultos de domingo e eventos especiais.
7. Os líderes participantes podem editar informações compartilhadas dos cultos gerados, sem alterar os vínculos de equipe se não forem responsáveis pela coordenação. Para cultos regulares futuros, horários podem mudar no mesmo dia, inclusive com escalações, se não houver conflito de agenda. Eventos publicados notificam os integrantes escalados. As regras de segurança anteriores continuam aplicáveis a eventos não gerados pela rotina.

## Validação manual

Confira a primeira semana e a mudança de mês, as datas da Santa Ceia, ensaios, um líder de cada equipe, a restrição de gravação a sua equipe, a revisão dos eventos especiais, e a lista de limpeza sem seleção automática. Teste em dados descartáveis ou em banco separado; não exclua eventos reais. A restauração do backup ainda deve ser validada.
