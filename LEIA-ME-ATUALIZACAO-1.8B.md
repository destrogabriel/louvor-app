# Louvor APP 1.8B — Formação vocal, logo e disponibilidade semanal

Base: versão 1.8A validada, com a correção do teste da 1.7C. Este pacote contém apenas arquivos alterados ou novos. Não substitui configurações, credenciais ou banco de dados.

## Formação vocal

- Em uma equipe com funções vocais ativas vinculadas, a tela de sugestão inicia com uma vaga para Tenor, Soprano, Contralto e Ministro de louvor (ou Ministro, se esse for o nome cadastrado).
- São utilizadas as funções autorizadas no vínculo do integrante à equipe; habilidades declaradas no perfil não concedem permissão para escalar uma voz.
- Se a função estiver no catálogo, mas ninguém estiver habilitado ou disponível, a vaga permanece em aberto. Funções ausentes/inativas no catálogo geram um aviso. Vocal genérico não preenche as vagas específicas.
- Equipes somente instrumentais não recebem vagas vocais por padrão. As quantidades continuam editáveis pelo líder, e a revisão manual permanece necessária. A formação é por equipe gerenciada; não é uma restrição global de todos os eventos, nem modifica escalas já existentes.
- Confira em Gerenciar integrantes se cada vocalista possui sua classificação correta e se os ministros possuem a função correspondente na categoria Ministração e direção. Não é necessário recadastrar quem já tem a função correta.

## Logo

O cabeçalho incorpora uma miniatura PNG de até 96 × 96 pixels na própria página. A imagem deixa de depender de uma requisição separada a cada navegação. O acesso continua limitado à igreja autorizada; o endpoint original de imagem mantém suas proteções. A miniatura é mantida apenas em memória do servidor, por versão da logo, e a autorização é verificada a cada página. Uma nova imagem ou a remoção da logo é refletida no próximo carregamento. A navegação segue sendo tradicional (recarrega a página), então a redução do piscar precisa ser confirmada no navegador.

## Disponibilidade recorrente

Em Minha disponibilidade, selecione a equipe, as datas inicial e final, e os dias da semana. Exemplo: todos os sábados durante três meses. Sem selecionar dias, o comportamento continua sendo o bloqueio de todo o intervalo.

A recorrência é semanal e limitada a 366 dias por registro. O sistema cria datas individuais agrupadas, preservando a integração com as consultas existentes de indisponibilidade. Se uma data coincidir com outra indisponibilidade ou escala publicada ainda não recusada da equipe escolhida, nada é criado. É possível remover uma data ou todas as datas atuais e futuras da série; datas passadas ficam preservadas. Nenhuma integração externa de calendário foi adicionada.

## Validação local

Com o ambiente virtual ativo e os arquivos anteriores preservados no Git:

```powershell
git diff --check
python manage.py check --settings=config.test_settings
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Esperados 318 testes (304 anteriores + 14 novos). Sintaxe Python, 15 testes isolados de algoritmo/recorrência e quatro cenários simulados do PWA foram aprovados no ambiente de preparação. A suíte Django não foi executada nesse ambiente por falta das dependências.

Após a aprovação dos testes, gere backup e confira o plano de migração (não execute ainda se encontrar alterações inesperadas):

```powershell
python scripts/backup_louvor.py
python manage.py migrate --plan
```

Nova migração esperada: `equipe.0007_unavailability_series_id` (campo opcional para agrupar datas). Se a versão 1.7C ainda não tiver sido migrada, confira também suas migrações pendentes. Nenhum banco foi alterado pela preparação do pacote.

## Testes manuais sugeridos

1. Confira a formação padrão e gere uma sugestão de uma equipe vocal. Valide se cada pessoa foi escalada apenas em sua função autorizada.
2. Simule uma voz indisponível e confira se a vaga fica em aberto.
3. Cadastre uma recorrência semanal para uma conta de teste e verifique uma data bloqueada e outra livre. Remova uma ocorrência e depois a série.
4. Navegue entre as páginas do menu e observe a logo no desktop e celular; troque a imagem em uma igreja de teste e confira a atualização.
