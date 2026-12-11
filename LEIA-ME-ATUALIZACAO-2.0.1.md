# Louvor APP 2.0.1 - Escalas por rodízio

## Antes de instalar

Este pacote incremental parte da versão 2.0 Beta com o ajuste de diagnóstico exclusivo do administrador já aplicado. Não substitui o .env, configurações do banco ou alterações locais que não estão no pacote. Confira `git status` antes de extrair. Use o banco isolado de testes para a suíte Django.

## Verificações

```powershell
git --no-pager diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

20 testes novos (5 isolados, 15 Django); são esperados 411 testes se a versão anterior tiver 391. A sintaxe Python, os 20 testes isolados de rodízio/algoritmo/recorrência e os testes JavaScript de PWA, ferramentas musicais e buscas foram verificados. Não foi possível instalar Django neste ambiente, portanto a migração e os testes Django não foram executados aqui.

Após a aprovação da suíte, gere um backup, confira `python manage.py migrate --plan` (nova migração `escalas.0007_weeklyrotation`) e aplique a migração com cuidado no ambiente correto. A leitura do backup não substitui um teste de restauração em um banco separado.

## Configuração

1. Como administrador global, abra Administração > Regras de escala.
2. Selecione a igreja, a equipe de louvor, a base da primeira semana e a outra base. Informe a segunda-feira inicial que corresponde à primeira base.
3. Selecione os registros existentes no catálogo para Soprano, Contralto, Tenor, Ministro de louvor, Guitarra, Bateria, Teclado, Contrabaixo e, opcionalmente, Violão. Confira os vínculos e as funções individuais.
4. Na agenda, use Montar escalas do mês > Montar por rodízio. Escolha igreja, mês e os cultos futuros em rascunho (até 20 por lote). Desmarque cultos excepcionais. Clique Gerar sugestões e revise as formações, os nomes e as vagas pendentes.
5. Ao confirmar, o sistema revalida a prévia e grava apenas as novas escalações e os vínculos de equipe necessários. Nenhuma publicação ou notificação automática. As escalações são pendentes, em rascunho.

## Regras desta primeira versão

- Alternância semanal contínua de segunda a domingo, inclusive entre meses e anos. Sexta: base; sábado e domingo: louvor + base. Não cria eventos. Só cultos regulares nos dias indicados; ensaios, congressos e outros tipos ficam na montagem manual.
- Uma vaga por função obrigatória. O violão pode ser desativado no lote e nunca é contabilizado como falta obrigatória. As funções são configuradas por registro do catálogo, não por nome ou suposição de habilidade.
- A sugestão filtra os vínculos ativos e habilitados, indisponibilidades e conflitos de horário. Evita sugerir a mesma pessoa em equipes diferentes na data local de início do evento; pode servir na mesma equipe na EBD e à noite, sem sobreposição. Prefere outros cantores antes de usar quem integra a base da semana. Se não houver candidato, deixa a vaga em aberto. Não exclui alguém simplesmente por fazer parte das duas equipes.
- O algoritmo combina as vagas obrigatórias de cada culto, em ordem cronológica, e usa os 90 dias anteriores para priorizar menor participação. O violão é considerado depois das vagas obrigatórias do dia. Não é uma otimização exaustiva global do mês.
- Preserva equipes especiais e escalações existentes; conflitos preexistentes não são apagados. Um rascunho sem escalações nem repertório pode ter a equipe principal trocada, após confirmação explícita da prévia. Se uma formação divergente já tiver escalações ou repertório, fica para revisão manual. Não altera eventos publicados, cancelados ou passados.
- O novo rodízio e sua configuração são exclusivos do administrador global nesta etapa, por envolver várias equipes e alterações de formação. A montagem individual e a edição manual permanecem disponíveis conforme as permissões existentes.
- O histórico registra a configuração e as alterações de eventos/escalações pelo fluxo de auditoria existente.

## Validação manual

Crie ou use cultos de teste em dois fins de semana consecutivos, marque uma indisponibilidade e vincule um músico às duas equipes. Gere uma prévia, verifique os resultados, faça uma mudança de disponibilidade antes de aplicar e confira se uma nova revisão é solicitada. Use dados de teste para não alterar a programação real. Verifique também o acesso de um líder sem permissão e um evento especial.
