# Suporte: chamados e como a equipe responde

Desde 24/12/2026. Tela `/app/suporte` (base: print 13 do protótipo do Sander, "Fale com a equipe").

## O que o cliente faz

- Lê as respostas rápidas ou abre um chamado (assunto, título e mensagem).
- Acompanha a conversa, escreve de novo e marca como resolvido. Escrever num chamado resolvido reabre.
- Vale para qualquer papel e plano, inclusive demonstração, só consulta e **bloqueado** (é por aqui que ele pede para liberar).
- Cada pessoa vê só os próprios chamados. Chamado de outra pessoa ou de outro espaço responde 404.
- Limites: 5 chamados novos e 30 mensagens por hora; 200 mensagens por chamado. Sem anexos nesta versão.
- "Em até 1 dia útil" só aparece para quem tem a assinatura ativa: é a promessa da tela Seu plano.

| Situação | Significa |
|---|---|
| Com a equipe (`aberto`) | o cliente escreveu por último; está na fila |
| Respondido (`respondido`) | a equipe respondeu |
| Resolvido (`resolvido`) | o cliente ou a equipe fechou |

## Quem é avisado

| Quando | Quem | Como |
|---|---|---|
| O cliente abre um chamado ou escreve | a equipe | e-mail para `SUPORTE_EMAIL`, com número e assunto. **Sem o texto e sem dados da pessoa** |
| A equipe responde | o cliente | sino e e-mail, com o link da conversa |

O e-mail da equipe não leva o conteúdo de propósito: ao excluir a conta, os chamados somem do banco, e uma cópia na caixa de entrada não sumiria.

Ligar o aviso da equipe, no `.env` da VPS (precisa de `EMAIL_ATIVO=true`):

```
SUPORTE_EMAIL=comercial@agromro.com
```

Depois rode `infra/vps/deploy.sh`. Vazia, o chamado é gravado do mesmo jeito e só aparece na fila do painel.

## Responder

Pelo painel da equipe, em `/admin/chamados` ([painel-admin.md](painel-admin.md)): a fila começa por quem espera há mais tempo.

- A resposta vai na hora e não tem como editar. Errou: responda de novo.
- Nunca peça senha ou dados de cartão. Se o cliente mandar, peça para ele trocar a senha.

Se o painel não abrir (ex.: envio de e-mail desligado), dá para responder por comando. Como `deploy`, na pasta do app:

```bash
cd /srv/agro-mro/app
infra/vps/dc run --rm -T --no-deps api python -m app.cli listar-chamados
infra/vps/dc run --rm -T --no-deps api python -m app.cli ver-chamado --id 12
infra/vps/dc run --rm -T --no-deps api python -m app.cli responder-chamado --id 12 --texto "Olá! No passo Colunas, escolha Depósito no campo Local."
infra/vps/dc run --rm -T --no-deps api python -m app.cli resolver-chamado --id 12
```

- `listar-chamados` mostra os que esperam resposta; com `--todos`, os 100 mais recentes.
- Resposta com várias linhas: troque `--texto` por `--texto-stdin` e envie um arquivo (`< resposta.txt`).

## Dados (migração 0020)

| Tabela | O que guarda |
|---|---|
| `support_tickets` | chamado: quem abriu, assunto, título, situação |
| `support_messages` | mensagens (`cliente` ou `equipe`) |

As duas têm `workspace_id`: apagar a conta apaga os chamados junto. Eles também entram na cópia dos dados (`suporte_chamados.csv` e `suporte_mensagens.csv`).

Código: `app/services/suporte.py`, `app/api/suporte.py`, `frontend/src/telas/suporte/`.
