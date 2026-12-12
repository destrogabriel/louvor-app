# Louvor APP 2.0.9 - Integrantes e organizacao dos rascunhos

Base: 2.0.7 validada. Este pacote inclui todos os arquivos da 2.0.8, com a
folha de estilos atualizada, e o ajuste de apresentacao da lista de integrantes.
Nao e necessario instalar a 2.0.8 separadamente. Sem novas migracoes.

## Integrantes

- O status pessoal ja existente aparece em um bloco destacado logo abaixo do
  nome. Se estiver vazio, o bloco nao e renderizado. O texto continua escapado
  pelo template Django e pode ocupar varias linhas.
- As equipes sao agrupadas por igreja. Administradores veem o nome de cada
  igreja uma vez por cartao. Integrantes comuns veem somente as equipes
  autorizadas; quando houver mais de uma igreja visivel, os nomes distinguem
  os grupos. O acesso aos perfis e as regras de permissao nao foram alterados.
- Cartoes na mesma linha possuem a mesma altura no desktop, com os botoes de
  perfil alinhados. No celular cada cartao usa sua altura natural.
- Mantidos os filtros, habilidades, foto e temas claro/escuro.

## Rascunhos

Inclui integralmente os comportamentos descritos em
LEIA-ME-ATUALIZACAO-2.0.8.md. Usar rascunhos de teste para validar a exclusao;
a limpeza coletiva nao deve remover eventos publicados nem escalas iniciadas.

## Validacao (PowerShell, ambiente virtual ativo)

    git --no-pager diff --check
    python manage.py check --settings=config.test_settings
    python manage.py makemigrations --check --dry-run --settings=config.test_settings
    python manage.py test --settings=config.test_settings

Tres novos testes Django para status opcional e escapado, agrupamento de equipes
e escopo de acesso. Se a 2.0.7 tinha 453 testes, a expectativa acumulada e 461.
Foram executados 19 testes isolados da logica de programacao e rodizio,
compilacao dos arquivos Python alterados e 14 cenarios de layout simulado no
Chromium (sete larguras, dois temas). A suite Django completa e a renderizacao
real do template com dados do banco nao foram executadas aqui, pois Django
nao esta instalado neste ambiente. Validar tambem no navegador e celular.
