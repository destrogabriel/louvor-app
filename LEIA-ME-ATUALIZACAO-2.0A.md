# Louvor APP 2.0A - Histórico e auditoria

Atualização incremental sobre a versão 1.9C (incluindo as correções anteriores). Aplique apenas sobre a versão 1.9 completa e validada.

## Funcionalidades

- Menu Administração > Histórico e auditoria (no celular, Mais > Administração).
- Somente usuários ativos com `is_superuser=True` podem consultar o histórico. Ser líder ou possuir apenas `is_staff=True` não concede acesso.
- Data e hora, autor (nome e ID), operação (criação, alteração ou exclusão), área, identificador do objeto e referências por ID.
- Valores anteriores e posteriores de campos estruturados, como status, publicações, funções, vínculos, datas e posições de repertório. Campos livres são indicados como alterados, sem armazenar o conteúdo. Senhas, hashes de senhas, tokens, chaves push, conteúdo de cifras e motivos privados não são registrados.
- Filtros por responsável, área, operação, ID e período; 25 registros por página. Os nomes atuais de certos objetos são apenas referências visuais, não cópias históricas.
- Não há interface de edição/exclusão do histórico, inclusive no Django Admin. Os registros não dependem de chaves estrangeiras para o autor ou objeto e são preservados se estes forem excluídos.

## Escopo e limites

A auditoria captura alterações efetivamente persistidas em modelos administrativos selecionados durante requisições autenticadas de escrita. Abrange igrejas, logos, equipes, funções, integrantes, eventos, escalações, substituições, repertórios, músicas, comunicados, convites e permissões de contas. Inclui as operações em lote conhecidas de cancelamento/revogação e reordenação do repertório. Alterações relacionais selecionadas (por exemplo, funções de integrantes e equipes adicionais) também são registradas.

Operações revertidas em transações não geram entradas persistentes. O histórico inicia depois da implantação; não reconstrói ações anteriores. Não é auditoria integral do banco: scripts, SQL direto, operações anônimas, tarefas automáticas e atualizações em lote não instrumentadas ficam fora do escopo. Preferências pessoais, indisponibilidades, conteúdo de notificações e leituras não são auditados. A proteção contra alterações é na interface da aplicação, não contra quem tem acesso direto ao banco. Backups existentes passam a incluir a nova tabela.

## Validação e implantação

1. Confirme que o Git está limpo e que a versão 1.9 está preservada.
2. Extraia o ZIP sobre a raiz do projeto.
3. Rode no ambiente virtual:

```powershell
git --no-pager diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Esperados: 381 testes (363 anteriores + 18 novos). A suíte Django precisa ser executada no ambiente local, pois as dependências não estavam disponíveis no ambiente de preparação. Compilação Python, 15 testes isolados de algoritmo/recorrência, 4 cenários do PWA, 18 testes de ferramentas musicais e 8 verificações de busca de referências foram aprovados.

Somente depois da aprovação dos testes, faça backup e confira o plano de migração:

```powershell
python scripts/backup_louvor.py
python manage.py migrate --plan
```

Migração nova: `painel.0001_auditentry`. Confira o banco de destino antes de aplicar. Em produção, coordene a aplicação da migração com o deploy do novo código.

Valide com contas de teste: publique um evento, altere a escala, confirme a alteração no histórico do administrador e confirme que um líder recebe HTTP 403 ao acessar diretamente `/administracao/auditoria/`. Não use dados reais desnecessariamente.
