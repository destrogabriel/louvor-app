# Louvor APP 1.8C - Escalas mensais e destaque do status

Atualizacao incremental para a versao 1.8B validada. Nao substitui .env, ambiente virtual, banco ou arquivos de backup. Nao inclui integracoes com calendarios externos.

## Status do perfil

O recado pessoal fica em um bloco separado abaixo do cabecalho de identidade, com rotulo Status, borda lateral e texto em italico. O bloco aparece no perfil do integrante e em Minha conta, inclusive no tema escuro. Quando vazio, nao ocupa espaco. A visibilidade e o limite de 150 caracteres existentes permanecem inalterados; o diretorio continua com seu resumo compacto.

## Escalas mensais

1. Acesse Agenda / Gerenciar eventos e clique em Montar escalas do mes.
2. Selecione uma equipe que voce pode gerenciar e um mes (atual ou futuro).
3. Consulte os eventos futuros em rascunho. Selecione os eventos que devem receber a mesma formacao. Para formacoes diferentes, gere lotes separados.
4. Informe os totais por funcao. A formacao vocal padrao continua sendo 1 Tenor, 1 Soprano, 1 Contralto e 1 Ministro de louvor, conforme as funcoes cadastradas e habilitadas. Nao sao feitas substituicoes por classificacoes vocais genericas.
5. Gere a previa: os eventos sao processados cronologicamente, priorizando menor numero de participacoes nos 90 dias anteriores (inclusive os compromissos ja programados e as propostas anteriores do lote). Consideramos indisponibilidades recorrentes, conflitos de horarios, papeis exclusivos e escala existente. A proposta maximiza o preenchimento dentro de cada evento, nao promete um otimo global para o mes.
6. Revise todos os eventos, os integrantes sugeridos e as vagas pendentes. Aplicar sugestoes do mes grava somente novas escalacoes pendentes, em uma transacao unica. As escalas continuam em rascunho, sem notificacoes. Revise os eventos e publique conforme necessario.

Limites iniciais: 20 eventos e 500 vagas solicitadas por lote; 20 vagas por funcao e 100 por evento. Previa assinada, vinculada a usuario/equipe/mes, com validade de 30 minutos. Se a disponibilidade ou a programacao mudar, revise a nova previa. Escalas publicadas e eventos cancelados/passados nao podem ser incluidos.

## Validacao local

No PowerShell, na raiz do projeto, com a venv ativa:

```powershell
git status
Expand-Archive -Path "$HOME\Downloads\louvor-app-atualizacao-1.8C.zip" -DestinationPath . -Force
git diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test painel.test_monthly_roster painel.test_member_profile --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Esperados 334 testes (318 anteriores + 16 novos). Os 15 testes isolados de algoritmo/recorrencia e os quatro cenarios simulados do PWA passaram no ambiente de preparacao. A sintaxe Python foi verificada. O Django nao esta instalado nesse ambiente, portanto a suite Django completa ainda precisa ser executada localmente. Nao ha nova migracao nesta etapa. Se ainda houver migracoes da versao 1.8B ou anteriores, verifique o plano e gere um backup antes de aplica-las. Nao publique sem aprovar a suite e conferir a montagem mensal em eventos de teste. Nenhum banco de producao foi acessado ou modificado pelo pacote.
