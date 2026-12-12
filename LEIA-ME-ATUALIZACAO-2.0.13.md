# Louvor APP 2.0.13 — Modo músico desativado

Atualização incremental sobre a versão 2.0.12, sem migrações.

- Retira os acessos ao Modo músico dos detalhes do culto e do repertório.
- Links antigos do Modo músico redirecionam ao repertório normal somente após a verificação de acesso ao evento.
- A exportação offline do modo fica desativada. Arquivos HTML já baixados não são apagados ou revogados.
- Mantém músicas, tons, links e permissões de edição do repertório. Cifras internas existentes continuam consultáveis em um painel recolhido no repertório.
- Não exclui código, músicas, escalações, dados ou campos do banco.

## Aplicação

Extraia o ZIP na raiz do projeto, sobrescrevendo os arquivos. Nenhuma variável de ambiente precisa ser configurada: `LOUVOR_MUSICIAN_MODE_ENABLED` tem valor padrão False. Se necessário, futuramente defina `LOUVOR_MUSICIAN_MODE_ENABLED=True` no ambiente e reinicie/republique o aplicativo para reativar o recurso.

```powershell
git --no-pager diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

## Validação

Foram aprovados os sete testes isolados de rodízio, os testes JavaScript de ferramentas musicais, instalação PWA e busca de referências, e a análise de sintaxe de 217 arquivos Python. Quatro novos testes Django foram adicionados; a execução completa não foi possível neste ambiente, que não possui Django. Total esperado: 481 testes, considerando 477 na versão anterior.

Teste manualmente como integrante e ministro: abra um culto publicado, consulte repertório, tom e links; verifique a ausência do botão Modo músico e confirme a edição autorizada. Links antigos do modo devem levar ao repertório, enquanto o endereço de exportação retorna 404. Nenhuma alteração de dados é necessária.
