# Louvor APP 1.9B — Cifras e ferramentas musicais

Pré-requisito: versão 1.9A com a correção de `painel/test_announcements.py` já validada.

## Novidades

- Cifra própria ou autorizada, opcional, cadastrada na biblioteca de músicas. Limite de 20.000 caracteres. Use acordes entre colchetes (ex.: `[C] [G/B] [Am7] [F]`) e registre o tom em que a cifra foi escrita. Não cole material sem autorização. Links externos continuam disponíveis.
- No Modo músico, os acordes reconhecidos são transpostos automaticamente do tom da cifra para o tom de execução se ambos forem reconhecidos e tiverem a mesma modalidade maior/menor. Notações desconhecidas ficam intactas; revise o resultado. Se os tons não forem compatíveis, o sistema informa o problema e exibe a cifra no tom original. Ajustes de semitons e restauração são locais e não modificam o repertório nem os dados do banco.
- Rolagem automática ajustável na área de leitura da cifra, interrompida ao trocar de música, ocultar a página ou chegar ao final.
- Metrônomo sonoro opcional, usa BPM da música quando informado. Sem BPM cadastrado, começa em 80 BPM e pode ser ajustado. O som só começa após ação do usuário; para ao trocar de música, fechar o painel ou sair da página. Disponibilidade depende da API de áudio do navegador. Não é um metrônomo sincronizado entre aparelhos.
- Mantém controle de acesso do repertório, conteúdo escapado e resposta sem cache. Não inclui armazenamento offline.

## Aplicação e validação (PowerShell)

Preserve o código local antes de extrair o pacote. Execute dentro do projeto, com o ambiente virtual ativo:

```powershell
 git --no-pager diff --check
 python manage.py check --settings=config.test_settings
 python manage.py makemigrations --check --dry-run --settings=config.test_settings
 python manage.py test --settings=config.test_settings
```

Esperado: 353 testes Django, sem falhas. Não aplique as migrações até que todos passem.

Se houver Node.js disponível, o teste adicional é `node scripts/test_musician_tools.js`.

Após testes aprovados, faça backup (`python scripts/backup_louvor.py`), confirme o plano (`python manage.py migrate --plan`) e aplique apenas as migrações esperadas. Nova migração: `musicas.0003_song_chords` (dois campos opcionais). Teste em uma música e um evento de demonstração, verificando transposição, rolagem, metrônomo, permissões e celular real. Depois faça o commit e deploy.

## Validação realizada na preparação

Sintaxe Python e JS; 18 testes isolados das ferramentas musicais; 15 testes de recorrência e algoritmo; quatro cenários de instalação PWA; interações em protótipo Chromium usando a marcação e scripts da tela (320, 375, 768 e 1280 px). Não foi possível executar a suíte Django aqui por falta das dependências. Nenhum banco de produção foi acessado.
