# Louvor APP 2.0.8 - Organizacao dos rascunhos

Base: 2.0.7 validada. Aplicar sobre essa versao. Sem migracoes.

## Montar escala do mes

- A lista principal mostra os eventos reais salvos que o usuario pode gerenciar. As sugestoes de cultos recorrentes ainda nao criados ficam recolhidas por padrao em Mostrar cultos a criar (N). A opcao Ocultar cultos a criar nao grava nem apaga dados. A lista volta recolhida ao acessar a tela.
- A sugestao automatica mantem o funcionamento anterior: pode criar cultos recorrentes ainda nao salvos, mesmo quando a lista esta recolhida. Nao publica automaticamente nem substitui escalas existentes.
- O botao Excluir rascunho abre a confirmacao individual ja existente, somente para administradores ou lideres da equipe principal, e retorna ao mes de origem. Se confirmado, pode remover as escalacoes e o repertorio daquele rascunho, preservando os cadastros da biblioteca. O historico de participacao e substituicoes impede a exclusao.
- Excluir rascunhos vazios (N) apresenta uma lista de cultos recorrentes futuros do mes, nao publicados, sob responsabilidade do usuario, sem escalacoes, repertorio, local, observacoes, avisos ou substituicoes. Exige confirmacao e assinatura temporaria da lista. Revalida cada evento sob bloqueio antes de excluir: se um registro mudou de elegibilidade, nenhum da selecao e removido. Eventos especiais permanecem fora da exclusao coletiva; use a exclusao individual se necessario. A lista apresenta ate 100 por vez.
- Cultos recorrentes excluidos podem voltar como sugestoes nao salvas, recolhidas por padrao. A limpeza nao desativa a recorrencia.

## Testar (PowerShell, venv ativa)

    git --no-pager diff --check
    python manage.py check --settings=config.test_settings
    python manage.py makemigrations --check --dry-run --settings=config.test_settings
    python manage.py test --settings=config.test_settings

Cinco novos testes Django em painel/test_rotation_roster.py. Se a versao anterior tinha 453 testes, a expectativa e 458. Foram executados 19 testes isolados de recorrencia, rodizio e combinacao de vagas, a compilacao dos arquivos Python e 24 verificacoes de layout simulado no Chromium (seis larguras, dois temas e paineis abertos/fechados). A suite completa Django nao foi executada neste ambiente, que nao tem o framework instalado.

Antes de publicar, validar a limpeza com rascunhos de teste e usar o backup habitual. Conferir que a exclusao em lote nao remove escalas iniciadas. Nao executar testes manuais de exclusao em eventos importantes de producao.
