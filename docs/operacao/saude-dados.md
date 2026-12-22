# Saúde dos dados

Tela `/app/saude-dados` (menu Dados). Mostra quantas posições têm cálculo completo e o que falta
nas outras, agrupado por causa, com a planilha para corrigir.

- Backend: `app/services/saude_dados.py` (causas) e `app/api/saude_dados.py` (rotas).
- As causas são calculadas junto com a Visão geral (parte `saude` do cache, formato 4). Depois do
  deploy, cada espaço recalcula a leitura uma vez.
- Nenhuma regra nova: cada causa é uma pré-condição que o motor V3 já aplica.

## Rotas

| Rota | Quem | O que faz |
|---|---|---|
| `GET /api/v1/saude-dados` | qualquer membro | nota geral + pendências (202 enquanto calcula) |
| `GET /api/v1/saude-dados/planilha/{causa}` | permissão `importar` | .xlsx no formato da importação de Dados Mestres |

## Planilha de correção

Traz a linha inteira do MD de cada posição (na importação, campo vazio grava vazio), com as
células a preencher em amarelo. XYZ e Comprabilidade que vieram do padrão vão vazios. O cliente
preenche e importa em Dados Mestres (acrescentar); o cálculo é refeito sozinho.

## Atenção (regra do motor, para o Sander)

Até 22/12/2026, uma posição **sem preço** ou **sem movimento no período** travava a ABC de
**todas** as posições com as mesmas datas (`abc_cohort_incomplete`). Desde a decisão do Sander de
22/12/2026 ([registro](../referencia/decisoes/2026-12-22-bateria-top10.md)) isso não acontece mais:
preço vazio ou zero entra na ABC como R$ 0,01 e posição sem movimento fica com ABC D. As duas
pendências continuam na tela para o cliente corrigir. Data inicial do saldo vazia vira a
pendência informativa "Data inicial do saldo assumida" (o período começa no movimento mais antigo).
