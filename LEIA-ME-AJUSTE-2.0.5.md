# Louvor APP 2.0.5 - Santa Ceia na EBD

Atualizacao incremental para a versao 2.0.4.

A regra de novos eventos recorrentes agora marca Santa Ceia do Senhor na EBD do primeiro domingo e no culto da terceira sexta-feira. O culto noturno de domingo nao recebe essa marca automaticamente. Os horarios, nomes, equipes e rodizio permanecem iguais.

Nao ha migracoes. O pacote nao modifica eventos ja criados. Para os primeiros domingos futuros que ja estejam na agenda, edite a EBD e marque a opcao Santa Ceia do Senhor; depois edite o culto noturno e desmarque essa opcao, se a marcacao estiver incorreta. Nao e necessario excluir nem recriar as escalas. A edicao de eventos publicados pode notificar os integrantes escalados, conforme o comportamento atual do aplicativo.

Extraia o ZIP na raiz do projeto, substituindo os arquivos existentes. Valide:

```powershell
git --no-pager diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Foram acrescentados dois testes (um de logica e um de integracao Django). Os 19 testes isolados de programacao, rodizio e matching foram executados com sucesso, incluindo a verificacao de 36 meses. A suite Django completa deve ser executada no ambiente do projeto.
