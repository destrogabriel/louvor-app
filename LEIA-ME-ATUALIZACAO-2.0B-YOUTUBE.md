# Louvor APP — complemento 2.0A: importação de músicas pelo YouTube

Atualização incremental para a versão 2.0A, validada pelo usuário. Não substitui o projeto completo e não altera o banco de dados.

## Funcionalidade

- No cadastro ou edição de uma música, cole um link de vídeo do YouTube e clique em **Consultar vídeo**.
- Confira o título e o canal retornados pelo serviço oEmbed do YouTube e selecione os campos que deseja preencher.
- O canal não é necessariamente o artista. O uso como artista é opcional e exige seleção explícita.
- A aplicação solicita confirmação caso seja necessário substituir um título ou artista já preenchido.
- Revise e salve a música normalmente. Nenhum registro é criado automaticamente pela consulta.
- Continue preenchendo manualmente o link da cifra, o tom, o BPM e as cifras próprias ou autorizadas.
- A consulta depende de internet e da disponibilidade do serviço. Vídeos privados ou restritos podem não retornar metadados. Nesses casos o cadastro manual permanece disponível.

## Aplicação

1. Preserve as alterações da versão 2.0A e confirme o estado do Git.
2. Extraia o ZIP na raiz do projeto.
3. Com o ambiente virtual ativo, execute:

```powershell
git --no-pager diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Resultado esperado: 399 testes (381 anteriores e 18 novos). Não há novas migrações.

## Validação local

- 9 testes isolados da consulta de metadados: aprovados com respostas simuladas.
- 6 verificações JavaScript da seleção de dados: aprovadas.
- Testes existentes isolados: 15 de algoritmo e recorrência, 18 de ferramentas musicais, 8 verificações de referências e 4 cenários do PWA aprovados.
- Protótipo em Chromium com serviço simulado: aprovado em 320, 375, 768 e 1280 px. Inclui revisão, preservação de dados, confirmação de substituição, invalidação da prévia, escape de conteúdo e envio de CSRF.
- 9 novos testes Django de integração preparados, mas ainda não executados neste ambiente (Django indisponível).
- O serviço real do YouTube e o fluxo em celulares devem ser testados no ambiente do usuário antes de publicar.

## Segurança

Consulta autenticada e autorizada somente para administradores e líderes de equipes gerenciadas, via POST protegido por CSRF. O servidor valida links individuais do YouTube, normaliza o identificador do vídeo e consulta exclusivamente https://www.youtube.com/oembed, com limite de resposta, timeout e sem seguir redirecionamentos. Não baixa áudio, vídeo, cifras nem letras e não precisa de chave de API.
