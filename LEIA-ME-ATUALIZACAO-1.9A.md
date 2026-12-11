# Louvor APP 1.9A - Interface de palco e navegação

## Base e instalação

Pacote incremental para o projeto 1.8C validado (334 testes). Inclui somente arquivos
novos ou alterados. Não altera configuração local, dependências, modelos ou migrações.
Preserve as mudanças locais antes da extração. Se houver mudanças posteriores à 1.8C,
compare os arquivos antes de sobrescrevê-los.

No PowerShell, na raiz do projeto e com o ambiente virtual ativo:

```powershell
git status
Expand-Archive -Path "$HOME\Downloads\louvor-app-atualizacao-1.9A.zip" -DestinationPath . -Force
git --no-pager diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Resultado esperado: 343 testes (334 anteriores + 9 novos). A suíte Django não
foi executada no ambiente de preparação por indisponibilidade das dependências.
Não execute migrações ou publique enquanto não passar a validação local.

## Navegação e tela inicial

- Próximo culto em destaque, pendências somente quando existirem, até três
  compromissos pessoais e um comunicado compacto (o mural continua no menu).
- Removidos os cartões numéricos e o painel de análise de substituições da home.
- O lembrete de WhatsApp e o convite de instalação do PWA continuam disponíveis.
- Minhas escalas > Minhas substituições: apenas pedidos do próprio usuário.
- Mais > Gestão ministerial / Administração > Substituições de escala:
  líderes gerenciam pedidos de suas equipes e administradores têm acesso global.
  A autorização é verificada no servidor; integrantes comuns não acessam essa rota.
- Botões com espaçamento e largura adaptável. Os pedidos e o fluxo de aprovação
  existentes são preservados, inclusive a escala original até a aprovação.

## Modo músico

Abra um evento acessível, entre em Repertório e selecione Abrir modo músico.
A interface tem fundo escuro, ordem de execução, tom de execução (ou original),
BPM quando cadastrado, observações do repertório, links HTTP(S) de cifra e referência,
fonte ajustável, seleção direta e controles anterior/próxima. As setas do teclado
funcionam em computadores. A navegação funciona em uma única página; sem JavaScript,
todas as músicas ficam disponíveis em sequência. Não altera repertórios nem escalas.

Tela cheia e manter tela ligada aparecem somente quando a API correspondente está
presente. O usuário precisa ativar a função; o navegador pode negar ou liberar o
bloqueio. A página exige acesso autorizado e é servida sem cache. Esta etapa não
armazena repertórios offline, não importa cifras externas e não contém metrônomo.

## Testes manuais

1. Integrante comum: ver e cancelar pedidos próprios; acesso à gestão negado.
2. Líder: abrir Mais > Gestão ministerial > Substituições; verificar escopo da
   equipe, aprovar/recusar e conferir histórico. Seus próprios pedidos permanecem
   disponíveis em Minhas escalas.
3. Administrador: analisar pedidos de todas as equipes.
4. Celular: conferir os espaços dos botões e a home, nos temas claro e escuro.
5. Repertório: conferir ordem, tom de execução, BPM, notas, links, próxima/anterior,
   fonte e ausência de navegação administrativa na tela de palco.
6. Navegadores reais: conferir tela cheia e manter tela ligada, quando suportados.
7. Conferir que a 1.8B foi migrada caso ainda não tenha sido publicada.

Validações realizadas: sintaxe Python e JavaScript, 15 testes isolados de recorrência
/ matching, quatro cenários PWA, e protótipos DOM/CSS/JS no Chromium nas larguras
320, 375, 430, 768 e 1280 px. O teste visual utilizou um cenário estático, não a
aplicação Django rodando. A suíte completa e os testes em aparelhos reais são pendentes.
