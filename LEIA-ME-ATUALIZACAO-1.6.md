# Louvor APP - atualização 1.6 (proposta)

Base recebida: `b7c2d313d6ed4d82b19600b6dec2711f02468cb6`.
Este pacote contém somente arquivos novos ou alterados. Não contém banco de dados, `.env`, credenciais, `.venv`, arquivos pessoais nem a pasta `.git`.

## O que mudou

- Remoção de integrantes: a confirmação mostra a quantidade e uma lista de até 25 escalações abertas, inclusive rascunhos e eventos em andamento. O superusuário pode confirmar a remoção forçada das escalações pendentes/confirmadas apenas daquele vínculo. Eventos, outros vínculos, conta, escalas encerradas, canceladas e recusadas são preservados. Se houver histórico ou dependências protegidas, o vínculo será arquivado e ficará fora da lista de gerenciamento; pode ser recuperado por um novo convite autorizado ou pela vinculação a partir de outra equipe. Convites pendentes daquele vínculo são revogados. A remoção comum já permitida aos líderes foi mantida; líderes não podem forçar remoção nem alterar outros líderes. Os líderes continuam podendo desativar membros comuns das equipes sob sua responsabilidade no editor de vínculo.
- WhatsApp obrigatório no cadastro de novas contas por convite. Utiliza o modelo privado e a validação brasileira existentes. Contas já existentes podem aceitar novos convites sem recriar o cadastro; recebem lembrete na página inicial caso não tenham o número. O número continua editável/removível em Minha conta e não é exibido no diretório.
- Campo de status opcional de até 150 caracteres, em Minha conta > Editar meu perfil. A visibilidade acompanha a autorização existente do diretório (integrantes ativos da mesma igreja e administração geral).
- PWA: aviso na página inicial, botão no menu, instruções adaptadas a Android/iOS/computador, opção Agora não durante a sessão da aba e ocultação quando a execução em modo instalado é detectada. A instalação real depende do navegador. O navegador pode não detectar uma instalação realizada anteriormente fora da janela atual.

## Aplicar no Windows

1. Confira se o diretório local está na versão correspondente ao ZIP fornecido e sem alterações pendentes. Se houver alterações locais, faça commit ou backup antes de extrair. Não substitua uma versão mais recente sem revisar as diferenças.
2. Salve o ZIP de atualização na pasta Downloads e abra o PowerShell na pasta `louvor-app`.

```powershell
git status
git rev-parse --short HEAD
Expand-Archive -Path "$HOME\Downloads\louvor-app-atualizacao-1.6.zip" -DestinationPath . -Force
.\.venv\Scripts\Activate.ps1
git status
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Os comandos com `config.test_settings` utilizam SQLite isolado, sem acessar o banco configurado no `.env`. Não execute o deploy até os testes passarem. Opcionalmente, com Node.js instalado, execute `node scripts/test_pwa_install.js`.

3. Faça backup do banco conforme `LEIA-ME-BACKUP.md`. As duas migrações já foram incluídas, não é necessário gerar novas migrações. Revise o plano de migração no ambiente de destino e aplique somente depois da validação e do backup:

```powershell
python manage.py migrate --plan
python manage.py migrate
```

Atenção: os dois comandos acima sem `--settings=config.test_settings` utilizam o banco definido pela configuração normal. Se o `.env` estiver conectado à produção, não os execute antes de planejar a publicação. Aplique as migrações no ambiente correto, antes de disponibilizar a nova versão, conforme seu processo de deploy.

4. Confira manualmente em ambiente de teste: remoção forçada com um integrante de teste que tenha escala futura e histórico; tentativa de forçar como líder; convite com e sem WhatsApp; status no perfil; instalação pelo Chrome Android e Safari iPhone. Depois revise o `git diff`, faça o commit e publique conforme o processo existente.

## Verificação efetuada nesta entrega

- Compilação sintática Python: aprovada.
- Verificação sintática JavaScript: aprovada.
- 10 testes de recorrência: aprovados.
- 4 grupos de testes simulados do controle PWA com Node.js: aprovados.
- A suíte Django completa não pôde ser executada: Django e outras dependências não estão instalados no ambiente de edição e a instalação via pip não retornou pacotes. Os testes foram acrescentados ao projeto para executar localmente. O teste de navegador real também não pôde ser executado porque a navegação local foi bloqueada pelo ambiente. Portanto a instalação em dispositivos reais, as migrações e os fluxos Django ainda precisam ser validados antes do deploy.
