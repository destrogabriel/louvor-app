# Louvor APP - ajustes finais da versão beta 2.0

Base: versão 2.0A com ou sem a atualização de importação YouTube. Este ZIP inclui integralmente o ajuste da central de notificações e substitui o importador pelo cadastro manual com pesquisas junto aos campos. Não há novas migrações. Não altere o banco antes de validar os testes.

## Cadastro e edição de músicas

- Título e artista alimentam os links de pesquisa, exibidos logo abaixo dos campos Link do YouTube e Link da cifra.
- O YouTube abre seus resultados de pesquisa em outra aba. O Cifra Club é localizado por busca Google restrita a cifraclub.com.br. Nenhuma consulta é disparada ao digitar, e não há importação automática nem chave de API.
- Antes de informar um título, é exibida uma orientação discreta. Os links são atualizados ao alterar o título ou artista. A pesquisa não modifica os campos.
- O usuário copia o endereço desejado e cola no campo correspondente. Tom original, BPM e observações permanecem disponíveis. Os campos de cifra interna e tom da cifra foram removidos do formulário de cadastro e edição, inclusive para requisições POST diretas. Links já gravados e cifras internas antigas são preservados no banco. Cifras internas antigas continuam disponíveis no Modo músico e no repertório offline; novas músicas usam apenas links externos para cifras. Nenhuma coluna foi excluída.
- Removidos os painéis de importação e de busca agrupada do cadastro. Os atalhos da biblioteca e do Modo músico não são alterados.
- A rota de consulta de metadados YouTube foi removida. Os arquivos antigos devem ser removidos após extrair este ZIP, inclusive os testes exclusivos do importador descontinuado. A extração de ZIP não exclui arquivos por si só.

## Aplicação pelo PowerShell

Execute dentro da pasta louvor-app, após conferir git status:

```powershell
Expand-Archive -Path "$HOME\Downloads\louvor-app-ajustes-beta-2.0-final.zip" -DestinationPath . -Force
@(
    'painel/youtube_views.py'
    'painel/youtube_metadata.py'
    'painel/static/painel/louvor_youtube_import.css'
    'painel/static/painel/louvor_youtube_import.js'
    'painel/test_youtube_import.py'
    'painel/test_youtube_metadata.py'
    'scripts/test_youtube_import.js'
) | ForEach-Object {
    if (Test-Path -LiteralPath $_) { Remove-Item -LiteralPath $_ }
}
```

## Validação

```powershell
git --no-pager diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Total esperado: 389 testes (381 da 2.0A + 5 da central de notificações + 3 novos testes do cadastro). Os 18 testes exclusivos do importador foram retirados junto com a funcionalidade. O teste de pesquisa existente foi adaptado à nova organização. Quatro testes antigos de cadastro de cifra interna foram substituídos por quatro testes de ausência dos campos, rejeição de alterações via POST (campos extras ignorados) e preservação do conteúdo existente.

Valide manualmente o cadastro/edição e a central de notificações em um aparelho real. Consulte também LEIA-ME-AJUSTE-NOTIFICACOES-2.0.md. As instruções antigas da importação de metadados do YouTube ficam substituídas pelas deste documento. A suíte Django completa precisa ser executada no ambiente local; a sintaxe Python e os testes isolados JavaScript foram verificados. O layout dos ajustes anteriores foi verificado no Chromium; a retirada destes campos deve ser conferida no navegador real.
