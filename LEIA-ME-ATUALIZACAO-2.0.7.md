# Louvor APP 2.0.7 — Montagem mensal simplificada

Atualização cumulativa para quem está na 2.0.4. Inclui as correções 2.0.5 (Santa Ceia na primeira EBD e terceira sexta-feira) e 2.0.6 (botões responsivos de edição/criação de eventos). Não há novas migrações.

## Fluxo mensal
- Abre o mês atual automaticamente; setas e seletor atualizam a programação sem botão Consultar.
- Editar escala em cada culto: cria apenas aquele rascunho, quando necessário. Eventos já existentes são preservados.
- Sugestão automática tem uma única entrada no mês. Preserva escalações existentes, rodízio, funções, disponibilidade e autorização por equipe. Cria os cultos padrão faltantes como rascunho, como nas versões anteriores.
- Os indicadores contabilizam vagas obrigatórias das equipes gerenciadas pelo usuário, sem contar recusas ou vínculos inativos. Eventos especiais e formações personalizadas não recebem indicadores de vagas padrão.
- Sugestões são revisadas e salvas em rascunho; publicação individual continua com as permissões existentes.
- Eventos futuros especiais aparecem na mesma lista, para montagem manual. A geração mensal automática continua restrita aos cultos padrão. Recursos individuais e avançados continuam disponíveis fora da montagem mensal.
- Ao editar uma escala pelo mês, é possível voltar ao mês; o formulário permanece aberto após adicionar/remover integrantes. A tela de revisão também preserva o retorno após publicar.

## Aplicação (PowerShell, raiz do projeto e venv ativo)
```powershell
Expand-Archive -Path "$HOME\Downloads\louvor-app-atualizacao-2.0.7.zip" -DestinationPath . -Force
git --no-pager diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
```
Esperados: 453 testes (448 da versão 2.0.6 + 5 novos). A suíte Django completa não foi executada neste ambiente por falta de Django e dependências. Foram executados os 19 testes isolados de lógica, os testes JavaScript existentes, a compilação Python e 16 cenários simulados de layout no Chromium.

## Verificação manual
Confira a agenda em celular, navegação de mês, criação de um só rascunho, inclusão consecutiva, preenchimento de vagas livres, retorno após salvar/publicar e permissões de um líder de equipe. Confira também o botão de ensaio e a Santa Ceia em um mês ainda não gerado. Os eventos já cadastrados não têm a tag alterada automaticamente.

Antes de publicar, confirme todos os testes e revise git status. Nenhum dado de produção foi modificado por esta atualização.
