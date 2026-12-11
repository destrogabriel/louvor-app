# Louvor APP 2.0.3 - Ajustes da agenda e escalas

Base: versao 2.0.2 (agenda simplificada, 433 testes). Este pacote substitui apenas os arquivos alterados e nao precisa de novas migracoes.

- Eventos recorrentes, montagem mensal e previa: paineis com espacamento, acoes empilhadas no celular e menu Outras opcoes em fluxo normal.
- Excluir rascunho retorna a aba Gerenciar eventos.
- Adicionar integrante mantem aberto o formulario da equipe; remover uma escalacao desse formulario tambem preserva a selecao.
- Rodizio: primeiro tenta preencher as vagas obrigatorias de todos os cultos do dia com integrantes distintos. Se nao houver alternativas, admite repeticao na mesma equipe para vagas obrigatorias, sinalizando na previa. O violao opcional nao provoca repeticao no mesmo dia. Continuam bloqueados conflitos de horario, indisponibilidades e troca entre Louvor e Base no mesmo dia nas sugestoes integradas.
- Sugestao individual e mensal por equipe: prefere pessoas nao escaladas em outro evento do dia; preserva as regras existentes.
- Nao exclui nem modifica escalas existentes automaticamente. A escolha e publicacao continuam com a lideranca.

## Validacao

```powershell
git --no-pager diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Esperados: 441 testes (433 anteriores + 8 novos). Sintaxe, 28 testes Python isolados e os testes JavaScript existentes verificados. Prototipos com os estilos do aplicativo conferidos no Chromium em 6 larguras, 2 temas, 3 telas. A suite Django e o visual em aparelho real ainda precisam ser verificados.
