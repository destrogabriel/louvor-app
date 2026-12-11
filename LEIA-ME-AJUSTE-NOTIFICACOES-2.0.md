# Louvor APP - ajuste da central de notificações (2.0 beta)

Base: 2.0A com a atualização de importação YouTube. Sem migrações.

- Resumo de avisos não lidos, confirmações pendentes, filtros e listas mantidos no topo.
- Controle por aparelho e personalização reunidos em um painel no final da central.
- Preferências recolhidas por padrão; salvar retorna ao painel e conserva a aba lidas/não lidas.
- Os quatro lembretes são habilitados por padrão. Preferências existentes são preservadas, inclusive ao reativar outro aparelho, porque valem para a conta. A desativação de push afeta apenas o aparelho atual, não a caixa de entrada.
- A personalização também fica acessível quando o push está desligado ou indisponível, para quem utiliza mais de um aparelho.
- O diagnóstico antigo fica acessível por um link dentro das opções avançadas. As permissões de diagnóstico não mudam.

## Validação

```powershell
git --no-pager diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Cinco novos testes de regressão; total esperado 404 se a base tinha 399. Teste manual: abra a central, confira a ordem, ative push em um aparelho real, abra as preferências, salve e confirme que a aba foi preservada. Desative e confirme que os avisos internos continuam visíveis. Confira em tema claro e escuro.
