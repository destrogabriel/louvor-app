# Louvor APP 2.0.6 - Ajuste de layout do formulario de eventos

Pacote cumulativo para aplicar sobre a versao 2.0.4 ou 2.0.5.
Inclui a correcao da Santa Ceia na primeira EBD do mes (versao 2.0.5).

## Ajuste de layout
- Reune as acoes do formulario de criacao/edicao de eventos em um bloco responsivo.
- No celular, os botoes Sugerir ensaio uma hora antes, Cancelar edicao e Salvar evento ficam em linhas separadas, com largura total e espacamento uniforme.
- Mantem o comportamento original do calculo de horario, as permissoes e a validacao do formulario.
- Nao altera escalas existentes nem requer novas migracoes.

## Validacao
Foram verificados 36 cenarios em Chromium usando a marcacao do bloco de acoes, os estilos do aplicativo e um formulario representativo, em nove larguras (320 a 1440 px), dois temas e com/sem a sugestao de ensaio. O clique foi testado nos 18 cenarios editaveis, preenchendo o horario sem enviar o formulario. Nao foi executada a suite Django completa nem o teste no Safari/iPhone real.

Aplique o ZIP na raiz do projeto e execute:

```powershell
git --no-pager diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

O total de testes esperado permanece 448, incluindo os dois testes da versao 2.0.5. Valide tambem a criacao e edicao de eventos no celular, nos temas claro e escuro.
