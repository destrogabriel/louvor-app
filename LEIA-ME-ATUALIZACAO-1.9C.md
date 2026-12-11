# Louvor APP - 1.9C: repertorio offline e referencias de ensaio

## O que muda

- Biblioteca, repertorio e modo musico: busca de cifras no Cifra Club (pesquisa Google restrita ao dominio), videos e videoaulas no YouTube. Os links cadastrados continuam tendo prioridade. Buscas sao abertas somente por acao do usuario, em sites externos; nao fazemos scraping, chamadas de API nem importacao automatica de cifras ou videos.
- Cadastro de musica: informe titulo e artista e abra a secao Encontrar cifra e video. Confira a versao e cole o endereco escolhido nos campos existentes.
- Modo musico: nos repertorios publicados e nao cancelados, o botao Baixar repertorio offline gera um HTML independente, com titulo/data do culto, ordem das musicas, tons, BPM, observacoes do repertorio e cifras internas proprias ou autorizadas. As ferramentas de palco sao incorporadas ao arquivo; nao ha requisicoes externas para carrega-las.
- O arquivo baixado e uma copia fixa, nao uma sincronizacao, e nao exige login para ser aberto. Guarde apenas em dispositivo pessoal, apague ao terminar e baixe novamente quando houver mudancas. Nao exporta escalas, contas, perfis, notas administrativas, URLs externas ou conteudo de outras igrejas. Videos/cifras de outros sites exigem conexao e nao sao baixados. O service worker continua sem armazenar paginas privadas.
- Abra o HTML no navegador com suporte a JavaScript; alguns visualizadores de arquivos do celular (especialmente no iOS) podem apresentar apenas o texto, sem as ferramentas interativas. Verifique antes do culto. Esta versao nao e uma biblioteca offline integrada ao PWA.

## Instalacao

Base: 1.9B, com os 353 testes aprovados. Preserve alteracoes locais e extraia o ZIP na raiz do projeto. Nao ha novas migracoes. Se houver migracoes anteriores pendentes, confira `python manage.py migrate --plan` e realize backup antes de aplica-las.

```powershell
git --no-pager diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Esperado: 363 testes (10 novos). A suite Django precisa ser executada no ambiente do projeto. Validacao local: sintaxe, 15 testes Python isolados, 18 testes das ferramentas musicais, quatro cenarios PWA, oito assercoes de busca e prototipo HTML com CSP em Chromium com rede desativada, em quatro larguras. A abertura direta de arquivos locais foi bloqueada neste ambiente de teste. A abertura em celulares reais permanece pendente.

## Validacao manual

1. Cadastre ou edite uma musica; confira as buscas pelo titulo/artista, salve um link escolhido e verifique a prioridade dele no repertorio.
2. Com um evento de teste publicado, inclua uma cifra interna autorizada com tom de referencia, BPM e tom de execucao diferente.
3. Abra Modo musico e baixe o HTML. Localize em Downloads/Arquivos, desligue a conexao e abra o arquivo em navegador compativel. Confira todas as musicas, tons, transposicao, metronomo e rolagem.
4. Confirme que o botao nao aparece em rascunhos, cancelados ou repertorios vazios e que os links externos nao estao no HTML.
5. Restaure a conexao, altere o repertorio e baixe nova copia. A anterior permanece congelada; exclua-a.

Nenhum servico pago, chave de API ou dependencia nova. A busca oficial de resultados dentro do Louvor APP (YouTube Data API) fica para uma etapa futura, com configuracao de chave, cotas e conformidade com os termos da plataforma.
