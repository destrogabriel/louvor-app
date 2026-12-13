# Louvor APP 2.0.14 - Instalacao orientada no iPhone

Base: 2.0.13. Atualizacao incremental, sem migracoes.

- O guia manual fica aberto na pagina inicial do iPhone/iPad, inclusive quando o iPad usa identificacao Macintosh com tela sensivel ao toque.
- O usuario pode recolher o guia ou dispensar o aviso durante a sessao. O acesso continua disponivel em Mais/menu lateral.
- Android e computador mantem o fluxo de instalacao nativa ou instrucoes alternativas.
- Quando o app e aberto pelo icone instalado, os controles de instalacao ficam ocultos. Uma visita posterior ao Safari comum pode exibir o guia novamente, pois o navegador nao confirma que o icone existe na tela inicial.
- No app instalado, se o servidor tiver Web Push configurado, o navegador oferecer suporte e a permissao ainda nao tiver sido decidida, o inicio apresenta um link para Notificacoes > Notificacoes no aparelho. Nenhuma permissao e solicitada automaticamente.
- Nenhuma alteracao no manifest, service worker, envio de push, escalas, permissoes ou banco.

## Aplicacao (PowerShell, na raiz do repositorio)

```powershell
Expand-Archive -Path "$HOME\Downloads\louvor-app-atualizacao-2.0.14.zip" -DestinationPath . -Force
git --no-pager diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
node scripts/test_pwa_install.js
```

A contagem da suite Django deve permanecer igual a da 2.0.13 (481 testes, se nao houve outras alteracoes).

## Validacao realizada no pacote

- Sintaxe Python e JavaScript.
- 10 grupos de testes de instalacao em Node.js (iOS/iPadOS, Android, desktop, standalone, permissoes, dispensar, armazenamento bloqueado).
- Demais scripts de testes JavaScript existentes.
- 48 cenarios simulados em Chromium: 6 larguras, 2 temas e 4 estados. HTML de teste reproduz o componente do template; nao e uma pagina Django real nem Safari/iOS.
- A suite Django completa nao foi executada neste ambiente (Django indisponivel). Testar no ambiente local antes de publicar.

## Validacao em aparelho real

1. Abrir pelo Safari em um iPhone ainda nao instalado e efetuar login.
2. Conferir o guia na tela inicial. Instalar por Compartilhar > Adicionar a Tela de Inicio e, quando disponivel, Abrir como App da Web.
3. Abrir pelo icone. Entrar novamente se necessario. O guia nao deve aparecer.
4. Se as notificacoes ainda nao foram autorizadas, abrir o link de configuracao e tocar em Ativar notificacoes. Autorizar manualmente. Conferir o comportamento ao voltar a tela inicial.
5. Conferir que Android continua oferecendo o prompt nativo quando disponivel.

O codigo nao instala automaticamente no iOS nem concede permissao de notificacoes sem o usuario.
