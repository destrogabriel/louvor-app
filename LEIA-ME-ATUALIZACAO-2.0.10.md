# Louvor APP 2.0.10 - Criacao dos cultos e previa compacta

Base: 2.0.9 ja aplicada. Este pacote incremental nao possui migracoes.

## Montar escala do mes

- Se os cultos recorrentes ainda nao foram cadastrados, o botao Criar cultos
  mostra a quantidade a criar. A acao cria somente os cultos futuros previstos,
  em rascunho, respeitando as configuracoes existentes e preservando eventos
  que ocupem os horarios. Nao escala integrantes nem publica eventos.
- A lista virtual Mostrar cultos a criar foi removida da interface.
- Se parte do mes ja estiver cadastrada, Criar cultos pendentes permite
  completar somente os horarios restantes. A sugestao automatica trabalha
  apenas com os cultos recorrentes ja cadastrados e elegiveis. Nao recria
  cultos excluidos nem gera novos eventos ao abrir a previa.
- Mantidas as permissoes preexistentes: lideres autorizados podem criar a
  programacao recorrente da igreja; as sugestoes sao restritas as suas equipes.
- A montagem manual, os eventos especiais, a exclusao de rascunhos, as regras
  de rodizio, a Santa Ceia e as escalações existentes foram preservados.

## Sugestoes do mes

- Resumo de quantidade de cultos, novas escalacoes e vagas obrigatorias em
  aberto. O botao Salvar sugestoes em rascunho fica antes da lista de cultos.
- Cultos recolhidos por padrao, com data, horario, titulo, numero de novas
  escalacoes e avisos de vagas em aberto, repeticao no dia ou ajuste de equipes.
- Ao abrir um culto, as funcoes e os nomes sugeridos aparecem por equipe.
  Navegadores com suporte ao agrupamento nativo de details mantem apenas um
  culto aberto por vez. A funcao de expansao funciona mesmo sem JavaScript.
- Salvar continua gravando as sugestoes no rascunho original e retornando ao
  mesmo mes. A assinatura e a revalidacao do lote permanecem inalteradas.

## Validacao (PowerShell, ambiente virtual ativo)

    git --no-pager diff --check
    python manage.py check --settings=config.test_settings
    python manage.py makemigrations --check --dry-run --settings=config.test_settings
    python manage.py test --settings=config.test_settings

Quatro novos testes Django, alem da atualizacao dos testes de comportamento
existentes. Se a 2.0.9 tinha 461 testes, a expectativa e 465. Foram executados
19 testes isolados da logica de recorrencia, rodizio e distribuicao, compilacao
Python e 48 cenarios de layout simulado no Chromium (seis larguras, dois temas,
quatro estados). Nao foi possivel executar a suite Django ou renderizar a pagina
real com dados do banco, pois Django nao esta instalado e nao esta disponivel
no indice de pacotes do ambiente. Validar no ambiente local antes do deploy.
