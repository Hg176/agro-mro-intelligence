# Notificações (sino): o que avisa e como publicar novidades

Desde 23/12/2026. Só dentro do sistema, no sino da barra de cima (no celular, na barra verde). **Sem e-mail** por enquanto (decisão do Hugo, 23/12/2026); a única exceção é a resposta do suporte, desde 24/12/2026.

## O que a pessoa recebe

| Aviso | Quem recebe | Quando |
|---|---|---|
| Casos de controle: "Saldo negativo: 12 posições novas" | todos os membros ativos do espaço, menos quem desligou aquele alerta | depois de cada cálculo da Visão geral (importação, mudança de regra), se alguma posição **entrou** no alerta |
| Fatura vencida | donos | webhook do Asaas (`PAYMENT_OVERDUE`) |
| Pagamento confirmado | donos | webhook do Asaas (fatura paga) |
| "Sua assinatura vence em 5 dias" / "vence amanhã" | donos | rotina diária, 5 dias e 1 dia antes do vencimento (assinatura ativa, já paga uma vez, sem fatura vencida) |
| "A equipe respondeu seu chamado" | quem abriu o chamado | quando a equipe responde (`docs/operacao/suporte.md`); este também vai por e-mail |
| Novidade do Agro MRO | todas as pessoas, em qualquer espaço | quando a equipe publica (comando abaixo); fica 180 dias |

Regras:

- **Um aviso por alerta, nunca um por item.** O sistema guarda, para cada alerta, as posições que estavam nele no cálculo anterior (`alert_states`) e conta só as que entraram. Quem só saiu não avisa.
- **O primeiro cálculo de cada espaço só guarda o ponto de partida**, sem aviso. Por isso, no dia do deploy ninguém recebe os 460 itens de saldo negativo de hoje como "novos": os avisos começam na próxima importação.
- AM-DAD-001 e AM-DAD-002 não avisam (a regra ainda não marca posição nenhuma).
- O mesmo aviso nunca entra duas vezes (chave única: webhook repetido, recálculo da mesma versão, rotina rodando duas vezes no dia).
- Cada pessoa escolhe os alertas em **Minha conta › Avisos no sino** (todos ligados por padrão). Aviso de plano e novidade não dá para desligar.
- Rotina diária (`limpar-demos`, timer `agro-demos`, 13:00 UTC): lembretes de vencimento e limpeza. Aviso lido há 90 dias e qualquer aviso com mais de 180 dias são apagados.
- O sino funciona em qualquer papel e plano, inclusive somente leitura e bloqueado (é só leitura e "marcar como lido").
- Apagar o espaço apaga os avisos dele junto.

Para mudar prazos e marcos: `app/services/notificacoes.py` (`MARCOS_VENCIMENTO`, `NOVIDADE_VALE`, `GUARDAR_LIDAS`, `GUARDAR_TODAS`).

## Publicar uma novidade para todos

Pelo painel da equipe, em `/admin/novidades` ([painel-admin.md](painel-admin.md)). Ou na VPS, como `deploy`, na pasta do app:

```bash
cd /srv/agro-mro/app
infra/vps/dc run --rm -T --no-deps api python -m app.cli publicar-novidade \
  --titulo "Agora o Agro MRO avisa você" \
  --texto "O sino mostra quando um caso de controle ganha posições novas e quando a assinatura está perto de vencer." \
  --link /app/casos-controle
```

- Título até 120 caracteres, texto até 1000. O link é opcional e só aceita uma tela do sistema (`/app/...`) ou um endereço `https://`.
- Aparece na hora, no sino de todo mundo (quem está com a tela aberta vê em até 2 minutos).

Ver as publicadas e tirar uma do ar (errou o texto: remova e publique de novo):

```bash
infra/vps/dc run --rm -T --no-deps api python -m app.cli listar-novidades
infra/vps/dc run --rm -T --no-deps api python -m app.cli remover-novidade --id 3
```

## Tabelas (migração 0019)

| Tabela | O que guarda |
|---|---|
| `notifications` | aviso de uma pessoa num espaço (tipo `casos`, `plano` ou, desde a migração 0020, `suporte`), lido ou não |
| `alert_states` | posições em cada alerta no último cálculo do espaço |
| `notification_preferences` | alerta desligado por pessoa (sem linha = ligado) |
| `news`, `news_reads` | novidades e quem já leu (globais, fora do escopo de espaço) |
