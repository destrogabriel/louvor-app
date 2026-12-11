# Louvor App

Sistema web para gerenciamento de equipes de louvor de igrejas: escalas, repertório, convites de membros e notificações, em um só lugar.

Feito para resolver um problema real de quem coordena uma equipe de louvor: montar a escala do mês sem depender de planilha e grupo de WhatsApp, saber quem está disponível, organizar o repertório de cada culto e avisar todo mundo sem retrabalho.

## Funcionalidades

- **Equipes e membros** — cadastro de igrejas, equipes, funções do ministério e perfis de membros com foto e contato.
- **Convites seguros** — entrada na equipe por convite com link, com controles de segurança, reativação e limites contra abuso.
- **Escalas inteligentes** — montagem de escala mensal e recorrente considerando disponibilidade e indisponibilidade dos membros, com detecção de conflitos de instrumento e função.
- **Substituições** — fluxo de solicitação e revisão de troca de escala entre membros.
- **Repertório** — biblioteca de músicas e repertório por evento, com reaproveitamento entre cultos.
- **Eventos** — eventos únicos e recorrentes, com atribuições por função e coordenação da equipe.
- **Comunicados e lembretes** — avisos para a equipe, preferências de lembrete e confirmação de leitura.
- **Notificações push** — Web Push (VAPID) para avisar escalas e mudanças, além de contato via WhatsApp.
- **Relatórios do ministério** — visão consolidada da participação e das escalas da equipe.
- **PWA** — instalável no celular, com ícones e experiência de aplicativo.
- **Backup** — scripts de backup do banco PostgreSQL com tratamento seguro de credenciais.

## Stack

- **Backend:** Python + Django 5.2
- **Banco de dados:** PostgreSQL (psycopg)
- **Servidor:** Gunicorn + WhiteNoise (arquivos estáticos)
- **E-mail transacional:** django-anymail (Brevo)
- **Push:** pywebpush (Web Push / VAPID)
- **Deploy:** Render
- **Configuração:** variáveis de ambiente com python-dotenv — nenhum segredo no código

## Estrutura do projeto

```
config/        Configurações do Django (settings, urls, wsgi/asgi)
igrejas/       Igrejas cadastradas
equipe/        Equipes, membros e funções do ministério
escalas/       Eventos, atribuições, substituições e disponibilidade
musicas/       Biblioteca de músicas e repertório
usuarios/      Contas, perfis, convites e segurança de acesso
notificacoes/  Push, comunicados e lembretes
painel/        Interface web (views e templates)
scripts/       Backup e utilitários operacionais
```

## Segurança

- Segredos (chave do Django, banco, API de e-mail) somente via variáveis de ambiente.
- `DEBUG` desligado por padrão; hosts permitidos configuráveis por ambiente.
- Convites com token, expiração e proteções contra reutilização indevida.
- Limite de tentativas na redefinição de senha.
- Dados de teste fictícios — nenhum dado pessoal real no repositório.

## Testes

O projeto conta com uma suíte de testes automatizados cobrindo escalas, substituições, convites, permissões de acesso, notificações, repertório e regras de recorrência:

```bash
python manage.py test
```

## Como rodar localmente

Pré-requisitos: Python 3.12+ e PostgreSQL.

```bash
git clone https://github.com/destrogabriel/louvor-app.git
cd louvor-app
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Crie um arquivo `.env` na raiz (nunca versione esse arquivo):

```env
DJANGO_SECRET_KEY=sua-chave-secreta
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
DB_NAME=louvor
DB_USER=postgres
DB_PASSWORD=sua-senha
DB_HOST=localhost
DB_PORT=5432
```

Depois:

```bash
python manage.py migrate
python manage.py runserver
```

## Autor

**Gabriel Destro Teixeira** — Analista de Sistemas Sênior
[LinkedIn](https://www.linkedin.com/in/destrogabriel) · [GitHub](https://github.com/destrogabriel)
