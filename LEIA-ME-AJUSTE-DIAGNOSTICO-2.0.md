# Louvor APP 2.0 Beta — Ajuste de diagnóstico e início

Aplicar sobre a versão beta final (commit 8e1861b, 389 testes aprovados).

- A página Administração > Diagnóstico de notificações é exclusiva do administrador global (`is_superuser`). Usuários comuns, líderes e contas apenas `is_staff` recebem HTTP 403 ao acessar a URL diretamente.
- A página de preferências continua disponível para todos os usuários autenticados. Não consulta os agregados técnicos. A ativação/desativação do push e as preferências individuais permanecem inalteradas.
- O diagnóstico mantém os totais pessoais do ADM, totais gerais e o estado do agendador, sem apresentar endpoints ou chaves dos aparelhos.
- Retirada a frase redundante PAINEL DO MINISTÉRIO da página inicial, mantendo a saudação.
- Nenhuma migração, alteração de configuração ou exclusão de arquivo necessária.

## Validação local (PowerShell, venv ativa)

```powershell
git --no-pager diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Esperados: 391 testes, sem erros. A suíte Django deve ser executada no ambiente do projeto; a validação neste pacote foi estática.

## Publicação após validação

```powershell
git status
git add .
git commit -m "fix: restringe diagnostico de notificacoes ao administrador"
git push origin main
```

Conferir o deploy no Render, a tela inicial e as notificações usando uma conta ADM, líder e integrante. A URL antiga de preferências continua funcionando; a URL nova de diagnóstico é /administracao/diagnostico-notificacoes/.
