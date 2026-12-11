# Louvor APP 1.8A — Montagem inteligente de escalas

## Requisitos

- Versão 1.7C instalada e corrigida; os 283 testes anteriores devem estar aprovados.
- A atualização é incremental e contém somente arquivos novos/modificados. Não substitui `.env`, configurações locais, migrações ou o arquivo de testes de lembretes corrigido.
- Nenhuma tabela nova ou migração é necessária. A integração externa com calendários foi retirada do roadmap a pedido do usuário; a agenda interna existente permanece intacta.

## Instalação e validação (PowerShell)

Dentro da pasta `louvor-app`, com o ambiente virtual ativo e a versão anterior preservada no Git:

```powershell
git status
Expand-Archive -Path "$HOME\Downloads\louvor-app-atualizacao-1.8A.zip" -DestinationPath . -Force
git diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test painel.test_smart_roster escalas.test_slot_matching --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Resultado esperado: 21 novos testes (16 Django + 5 isolados), total de 304 testes. Não se espera alteração de modelos nem migrações.

## Como usar

1. Crie ou abra um evento futuro ainda não publicado (rascunho).
2. Na seção de escala, procure **Gerar sugestão** ao lado da equipe que você gerencia.
3. Informe o total desejado por função (não o número adicional). Zero ou campo em branco ignora a função. Limites: 20 por função, 100 no total.
4. Gere a prévia: os existentes, novos sugeridos e faltantes são apresentados por função. Não há gravação nessa etapa.
5. Revise e escolha **Aplicar sugestão**. O sistema revalida a mesma prévia, com validade de 30 minutos. Se o cenário mudar, apresenta uma nova prévia sem aplicar automaticamente. Se alguma gravação falhar, todas as novas escalações daquela operação são revertidas.
6. Faça ajustes manuais, revise e publique pelo fluxo existente. As novas escalações começam pendentes. A montagem não publica nem dispara notificações por si só.

## Regras

- Administrador e líderes podem montar a escala apenas nas equipes sob sua gestão que participam do evento.
- O sistema exclui usuários/vínculos inativos ou removidos, funções inativas, indisponibilidade registrada em vínculos ativos, eventos sobrepostos (incluindo rascunhos) e duplicidades.
- Uma pessoa pode ter um instrumento e uma função vocal **ou** de ministração, conforme as regras existentes. Funções técnicas/outros seguem as regras já existentes, que permitem funções distintas.
- A carga de trabalho considera eventos programados na mesma igreja durante os 90 dias anteriores à data do evento-alvo, incluindo rascunhos futuros que precedam essa data, contando cada evento uma única vez por pessoa. Escalações recusadas e eventos cancelados não entram nessa contagem. Prioridade para menor frequência, depois quem ainda não está escalado neste evento e participação mais antiga.
- O algoritmo busca preencher o máximo de vagas possíveis, respeitando a capacidade de cada grupo de funções e usando a prioridade acima como preferência. A distribuição é uma heurística, não uma garantia de equilíbrio global para um mês inteiro. Planejamento de vários eventos e indisponibilidade recorrente são etapas futuras.
- Escalações existentes nunca são excluídas, editadas ou sobrescritas; recusas e registros inativos são mantidos e não contam como vagas preenchidas. A disponibilidade considerada é a registrada, não uma confirmação real do integrante.
- Em caso de falta de pessoas, as vagas ficam indicadas na prévia. É possível aplicar as vagas preenchidas e ajustar manualmente as demais.
- Foram usadas as travas de evento e de vínculos e as validações do projeto. A validação em concorrência real com PostgreSQL e testes de navegador/celular ainda deve ser realizada; não foram alterados todos os demais fluxos de edição do aplicativo.

## Validação manual

- Líder: abrir um rascunho da equipe, sugerir duas funções e verificar as vagas faltantes.
- Verificar um músico com vários instrumentos, uma pessoa indisponível e outra escalada em um evento simultâneo.
- Conferir que uma escalação já existente e suas observações permanecem intactas.
- Gerar a prévia, mudar a disponibilidade em outra sessão e tentar aplicar: deve pedir nova revisão.
- Aplicar e verificar que o rascunho continua não publicado, as novas participações estão pendentes e o integrante não recebeu uma notificação de publicação antes da hora.
- Conferir com um líder de equipe adicional e um integrante comum que o acesso é restrito.
- Testar em celular e computador.

O ambiente local do usuário usa Supabase: utilize registros de teste ou banco de homologação e faça backup antes de testes que gravam dados. A leitura de backup anterior foi validada, mas não a restauração.

## Validação realizada no ambiente de elaboração

- Sintaxe Python compilada.
- Cinco testes unitários isolados do algoritmo aprovados, incluindo 120 casos comparados com a busca exaustiva.
- Dez testes de recorrência aprovados.
- Quatro cenários simulados do PWA aprovados.
- Django e dependências do projeto não disponíveis no ambiente de elaboração; os 16 testes de integração novos, a suíte completa e a validação real da interface permanecem pendentes.

Após os testes, revise as mudanças (`git status`, `git diff --check`) e publique pelo Git/Render seguindo o fluxo habitual. Não há nova migração nesta etapa, desde que a versão 1.7C já tenha sido migrada.
