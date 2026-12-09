# Louvor APP - Etapa 34.4 / Backup

Extraia o ZIP na raiz do projeto. Nenhum arquivo existente sera substituido.

## Preparacao

- No Supabase, confirme a versao do servidor com `SHOW server_version;` no SQL Editor.
- Instale as ferramentas de linha de comando do PostgreSQL para Windows, de preferencia da mesma versao principal: https://www.postgresql.org/download/windows/
- Use `pg_dump --version` e `pg_restore --version` para verificar o PATH. Se necessario, use `--pg-bin` com a pasta bin da instalacao.
- Execute no terminal PowerShell do projeto, com o ambiente virtual ativo.

## Gerar a copia

```powershell
python scripts/backup_louvor.py
```

Confira o host e o banco exibidos e digite BACKUP. O script le as mesmas variaveis DB_* do projeto, respeitando DJANGO_ENV_FILE e as variaveis ja definidas no ambiente. Nao compartilhe o .env. O dump usa SSL obrigatorio; se voce configurar PGSSLROOTCERT com o certificado CA apropriado, usa verify-full.

Se o PATH nao estiver configurado, exemplo para PostgreSQL 17:

```powershell
python scripts/backup_louvor.py --pg-bin "C:\Program Files\PostgreSQL\17\bin"
```

Ajuste o numero da versao conforme a instalacao. Os arquivos sao criados em $env:USERPROFILE\LouvorBackups, fora do Git. O script confere a lista de tabelas essenciais e le todo o arquivo com pg_restore, sem executar SQL de restauracao. Ele gera tambem um SHA-256. Isso nao substitui um teste de restauracao.

## Escopo e seguranca

O backup inclui estrutura e dados do esquema public, onde ficam as tabelas Django do Louvor APP. Nao copia outros esquemas, roles globais, arquivos do Supabase Storage, codigo-fonte ou credenciais externas. Os arquivos podem conter dados pessoais, hashes de senhas, sessoes e convites; use armazenamento privado, criptografado e autorizado. Mantenha uma segunda copia protegida em local separado. Nunca envie o backup pelo chat, GitHub ou WhatsApp. Nenhum backup antigo e removido automaticamente. Nao restaure sobre producao para testar.

Rotina sugerida: diariamente enquanto o app estiver em uso e antes de migracoes. Retencao inicial: 7 diarios e 4 semanais, apos verificar as copias e as necessidades da igreja. Agendamento e exclusao por retencao ainda nao foram configurados.

## Testes sem banco real

```powershell
python scripts/test_backup_louvor.py
```

Os testes simulam as ferramentas PostgreSQL e conferem criacao do arquivo, hash, tratamento de falhas, checagem de tabelas e bloqueio de destino dentro do Git. Nao acessam o Supabase. A restauracao real deve ser homologada separadamente.
