# Louvor APP 2.0.2 — Agenda simplificada

Atualização incremental para a versão 2.0.1 (programação regular e rodízio).

## Agenda

- **+ Novo evento:** cultos especiais, ensaios, congressos e eventos avulsos.
- **Montar escala do mês:** selecione a igreja e o mês, confira os cultos e escolha montar manualmente ou receber sugestões automáticas. Os cultos padrão que faltam são criados em rascunho. A sugestão precisa de confirmação antes de salvar as escalações. Nada é publicado automaticamente.
- **Eventos recorrentes:** edite e salve os nomes, horários e antecedência do ensaio dos três cultos padrão. Alterações afetam novas criações, não eventos existentes. A configuração é compartilhada pela igreja e pode ser alterada pelos líderes das equipes do rodízio.

As regras de rodízio, funções vocais/instrumentais, disponibilidade e restrição de atuação em duas equipes no mesmo dia continuam sendo utilizadas. Cultos existentes e formações excepcionais são preservados. Eventos avulsos ficam em Outros eventos do mês e são montados manualmente. A geração antiga por equipe, séries avulsas e a limpeza seletiva de rascunhos continuam acessíveis em Outras opções. Se ainda não houver rodízio configurado, use Regras de escala (ADM).

Horários padrão: sexta 19h–21h, domingo EBD 9h–11h30 e culto à noite 18h–20h. Ensaio dominical: 60 minutos antes. Santa Ceia na terceira sexta e no culto da noite do primeiro domingo.

## Validação e publicação

Extraia o ZIP na raiz do projeto. Execute os testes no ambiente isolado antes de aplicar a migração:

```powershell
 git --no-pager diff --check
 python manage.py check --settings=config.test_settings
 python manage.py makemigrations --check --dry-run --settings=config.test_settings
 python manage.py test --settings=config.test_settings
```

Resultado esperado: 433 testes (425 anteriores + 8 novos). A sintaxe Python e os 26 testes isolados de algoritmo/recorrência foram validados na preparação; a suíte Django ainda deve ser executada no seu ambiente.

Após os testes, faça backup, confira `python manage.py migrate --plan` e aplique a migração `escalas.0009_weeklyrotation_program_settings` se for a única pendente esperada. Valide a criação manual e automática usando rascunhos e uma conta de líder antes de publicar.
