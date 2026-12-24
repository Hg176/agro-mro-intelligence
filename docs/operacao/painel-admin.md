# Painel da equipe (`/admin`)

Desde 24/12/2026 (pedido do Hugo). Endereço: `https://agromro.com.br/admin`. É onde a equipe responde chamados, acompanha as contas e vê se o sistema está em ordem, no computador ou no celular.

## Quem entra

Só quem foi marcado como equipe por comando, na VPS. Ser dono da própria conta não dá acesso, e nenhuma tela dá essa marca.

```bash
ssh agro-deploy
cd /srv/agro-mro/app
infra/vps/dc run --rm -T --no-deps api python -m app.cli marcar-equipe --email voce@exemplo.test
infra/vps/dc run --rm -T --no-deps api python -m app.cli listar-equipe
infra/vps/dc run --rm -T --no-deps api python -m app.cli desmarcar-equipe --email voce@exemplo.test
```

- A pessoa precisa já ter conta no Agro MRO. `desmarcar-equipe` vale na hora, até com o painel aberto.
- Quem é da equipe não troca o próprio e-mail pela tela (o link do painel vai para ele). Para trocar: `desmarcar-equipe`, trocar em Minha conta, `marcar-equipe` de novo.
- Quem não é da equipe vê "página não encontrada" em `/admin`, e toda rota do painel responde 404.

## Como entrar

1. Entre no sistema normalmente e abra **Painel da equipe** no menu (ou `/admin`).
2. Clique em **Enviar link**. Ele chega no e-mail da conta, vale 15 minutos e só uma vez.
3. Abra o link **no mesmo navegador** em que pediu. O painel fica aberto por 12 horas naquele navegador; depois pede outro link.

Precisa do envio de e-mail ligado (`EMAIL_ATIVO=true`, `email.md`). Desligado, o painel não abre: use os comandos.

## Telas

| Tela | O que mostra | O que dá para fazer |
|---|---|---|
| Chamados | quem espera resposta, do mais antigo para o mais novo, com o tempo de espera; também respondidos e resolvidos | abrir, responder, resolver. Ao lado: plano, último acesso e última importação do cliente |
| Clientes | nome, e-mail, plano, situação da assinatura, itens usados, último acesso, última importação; busca e filtros | só leitura, com duas ações na conta: **desbloquear** e **cancelar exclusão** |
| Cobrança | faturas vencidas e o que vence nos próximos 7 dias | abrir a conta do cliente |
| Saúde | fila de e-mail, fila de cálculo, último backup, espaço em disco | só leitura |
| Números | contas novas, demonstrações que viraram assinatura e cancelamentos, nos últimos 6 meses | só leitura |
| Novidades | o que foi publicado no sino de todo mundo | publicar e tirar do ar (`notificacoes.md`) |
| Registro | quem da equipe entrou, viu ou fez o quê, e quando | só leitura |

Os comandos antigos (`responder-chamado`, `desbloquear-conta`, `cancelar-exclusao`, `publicar-novidade`) continuam valendo.

## Como ler cada número

- **Espera do chamado:** conta desde a primeira mensagem do cliente ainda sem resposta. "Passou de 1 dia útil" só aparece para quem tem assinatura ativa (é a promessa de Seu plano) e não desconta feriado.
- **Itens usados:** posições (item + local) nos dados mestres. O limite de 1.000 do plano pago é só declarado; o sistema não trava a importação.
- **Perto de vencer:** renovações e fins de período já cancelados nos próximos 7 dias.
- **Fila de e-mail:** "atenção" se o mais antigo espera há mais de 15 minutos, ou se algum falhou nos últimos 7 dias.
- **Fila de cálculo:** "atenção" se o mais antigo espera há mais de 30 minutos, ou se algum falhou.
- **Último backup:** "atenção" depois de 26 horas (a rotina é diária) ou se a cópia externa (R2) não foi feita. "Sem informação" = o arquivo de situação não existe ou não deu para ler; não quer dizer que está tudo bem.
- **Disco:** "atenção" a partir de 80%.
- **Números do negócio:** contas da equipe ficam de fora. A porcentagem é das contas abertas nos últimos 6 meses (quantas delas já pagaram) e só aparece se houve alguma. Contas apagadas antes do painel não deixaram registro e não entram.

## De onde vem a situação do backup

O site não enxerga a pasta dos backups (tem os dumps). No fim de um backup completo, `backup_diario.sh` grava só a data e o motivo em `/srv/agro-mro/estado/backup`, que o contêiner da API lê sem poder escrever (`ESTADO_DIR`). O deploy já faz um backup antes de migrar, então a informação aparece logo no primeiro.

## O que fica de fora, de propósito

- Entrar como o cliente e ver dados de estoque dele (LGPD).
- Apagar conta, trocar senha de cliente e dar a marca de equipe: seguem por comando (`usuarios.md`).

## Registro e dados (migração 0021)

| Onde | O que guarda | Por quanto tempo |
|---|---|---|
| `users.is_staff` | a marca de equipe | até `desmarcar-equipe` |
| `user_sessions.staff_until` | até quando o painel fica aberto naquela sessão | 12 horas |
| `staff_access_tokens` | sha256 do link de confirmação | uso único, 15 minutos |
| `staff_log` | quem da equipe, o quê, quando e o número da conta. Sem nome, e-mail ou texto do cliente | 1 ano |
| `closed_accounts` | datas de uma conta apagada (criou, pagou, cancelou, apagou), sem nada da pessoa | sem prazo: é só estatística |

Toda ação entra no registro na mesma transação: se o registro falhar, a ação não acontece. Abrir a mesma tela de novo em menos de 10 minutos não repete a linha.

Este é o único lugar do sistema que lê dados de mais de uma conta. Por isso as rotas ficam só em `app/api/admin.py`, e o teste `test_admin_api.py` confere que cliente comum recebe 404 em todas.

Código: `app/services/equipe.py` (acesso), `app/services/painel.py` (leituras), `app/api/admin.py`, `frontend/src/telas/painel/`.
