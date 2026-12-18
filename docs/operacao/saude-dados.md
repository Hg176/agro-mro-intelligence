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

Uma posição **sem preço** ou **sem movimento no período** fica fora da base da ABC e trava a ABC
de **todas** as posições com as mesmas datas (`abc_cohort_incomplete`). Sem ABC não há nível de
serviço, e ES/PP/EM saem NC. A tela mostra quantas posições cada uma trava.
