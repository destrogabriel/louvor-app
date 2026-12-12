# Louvor APP 2.0.4 - Selecao manual de integrantes

Base: 2.0.3 com a atualizacao de agenda e rodizio ja aplicada.

- O seletor de integrantes omite os vinculos sem funcoes restantes para o evento.
- Uma funcao ja registrada para o mesmo vinculo e evento nao aparece novamente, inclusive se a escala anterior foi recusada. Para reconvidar na mesma funcao, remova a escala anterior antes de incluir novamente.
- As regras atuais de funcao vocal/instrumental, indisponibilidades, conflitos e autorizacao permanecem. O integrante que ainda possui outra funcao compativel continua na lista; a selecao manual continua permitindo as excecoes ja autorizadas.
- Ao remover uma escala, os nomes elegiveis voltam a aparecer na lista atualizada.
- O queryset usado para validar POSTs permanece autorizado e completo, de modo que os erros de conflito continuam sendo tratados no servidor.
- Nenhuma migracao ou mudanca nos dados existentes.

Arquivos: painel/agenda_forms.py e painel/test_instrument_conflicts.py.

Validar no ambiente virtual:

    python manage.py check --settings=config.test_settings
    python manage.py makemigrations --check --dry-run --settings=config.test_settings
    python manage.py test painel.test_instrument_conflicts --settings=config.test_settings
    python manage.py test --settings=config.test_settings

Esperado: 446 testes se a base possui 441. Foram adicionados 5 testes Django.
Verificados neste ambiente: sintaxe, 28 testes isolados existentes e 4 cenarios isolados do filtro. A suite Django permanece pendente (Django nao instalado neste ambiente).
