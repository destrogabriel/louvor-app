# Louvor APP 2.0.11 - Repertorio e domingos consecutivos

Atualizacao incremental sobre a versao 2.0.10. Extraia o ZIP na raiz do repositorio local. Nao substitua o .env. Nao ha novas migracoes.

## Alteracoes

- Retirado o link "Voltar ao resumo" da previa mensal. Mantido o botao de salvar no topo e o retorno ao mes.
- Rodizio: prioriza pessoas que nao estao escaladas no domingo anterior ou posterior, inclusive quando as datas atravessam meses ou anos. Considera as escalas salvas e as sugestoes da propria previa. Mantem a preferencia por pessoas diferentes no mesmo dia, as restricoes de equipe e disponibilidade, as funcoes obrigatorias e a cobertura de vagas. Quando nao houver alternativa, uma repeticao pode ser sugerida e sera sinalizada. A montagem manual permanece livre dentro das validacoes existentes.
- A escolha dos louvores continua manual. Nao gera repertorios automaticamente nem estabelece limite de duas musicas.
- O ministro escalado em culto publicado, nao cancelado, ainda nao encerrado, com usuario, vinculo e funcao ativos e escala nao recusada, pode adicionar musicas existentes, editar o tom/observacoes, ordenar e retirar musicas do repertorio daquele evento. A funcao e identificada pela configuracao do rodizio ou pelos nomes Ministro de louvor / Ministro na categoria Ministracao e direcao.
- A permissao tambem funciona ao adicionar uma musica a partir da biblioteca. Nao libera a criacao/edicao de musicas na biblioteca geral, a edicao de escalas, a publicacao de eventos ou os demais cultos. Os acessos anteriores de administradores e lideres foram mantidos.
- Sem alteracao automatica de escalas ou repertorios existentes.

## Validacoes

No ambiente de preparacao, passaram 31 testes isolados de recorrencia, calendario, matching e rodizio, a compilacao Python e os scripts de teste JavaScript. Foram adicionados 12 testes, dos quais 2 isolados ja executados e 10 de integracao Django ainda pendentes. Django nao esta instalado neste ambiente; executar a suite completa no ambiente local antes de publicar. Se os 465 testes da versao anterior se mantiverem, o total esperado e 477.

```powershell
git --no-pager diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Validacao manual: com usuario comum escalado como ministro em um culto de teste publicado, verificar que a aba Repertorio permite adicionar duas musicas, editar e reorganizar. Em outro culto, deve ser somente consulta. Recusar a escala ou remover o integrante deve revogar a edicao. Testar a sugestao de dois domingos seguidos com candidatos alternativos e com vagas escassas. Confirmar que os repertorios existentes permanecem intactos.
