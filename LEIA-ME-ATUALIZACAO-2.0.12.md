# Louvor APP 2.0.12 - Botoes responsivos da agenda

Atualizacao incremental sobre a 2.0.11 ja aplicada. Contem somente o template compartilhado dos botoes da agenda e a folha de estilos existente. Nao altera rotas, permissoes, escalas, repertorios, eventos ou o banco de dados.

- Celular abaixo de 360 px: tres botoes em linhas separadas.
- De 360 a 599 px: Novo evento e Escala do mes lado a lado; Eventos recorrentes em largura total.
- De 600 a 767 px: tres botoes em uma linha.
- Desktop: layout flexivel anterior e rotulo completo Montar escala do mes.
- Areas de toque mobile de pelo menos 44 px; cores e temas preservados.

## Aplicacao (na raiz do projeto, com o ambiente virtual ativo)

```powershell
Expand-Archive -Path "$HOME\Downloads\louvor-app-atualizacao-2.0.12.zip" -DestinationPath . -Force
git --no-pager diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Nenhuma migracao ou novo teste Django. A quantidade esperada permanece a mesma da versao 2.0.11 (477, conforme o roteiro anterior).

## Validacao

48 cenarios estaticos simulados no Chromium com o template de acoes, as folhas CSS existentes, 12 larguras (320 a 1280 px), dois temas e duas variantes de rotas. Sem extrapolacao horizontal; alinhamento e rotulos verificados. As rotas do template permanecem identicas e a classe CSS nova nao afeta outros grupos de botoes. A suite Django completa nao foi executada aqui (framework indisponivel). Validar no celular real antes de publicar.
