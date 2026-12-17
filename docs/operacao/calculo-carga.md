# Teste de carga da fila de cálculo (16/12/2026)

Massa **sintética** (`tools/sintetico/gerar_planilhas.py`, 4 movimentos por posição, 730 dias),
importada pelas rotas de verdade com `CALCULO_NA_FILA=true`. O serviço de cálculo rodou num
processo separado (`python -m app.calculo.worker --uma-vez`), como na VPS. Máquina: contêiner de
desenvolvimento (não é a VPS; a VPS KVM 2 tem 2 vCPU e 8 GB, os tempos lá podem ser diferentes).

    cd backend
    ../.venv/Scripts/dotenv.exe -f ../.env run -- ../.venv/Scripts/python.exe ../tools/sintetico/medir_fila.py \
        --tamanhos 1000,5000,15000,15000

## Resultado

4 espaços pedidos quase juntos (1 mil, 5 mil e dois de 15 mil posições). O serviço calculou um
por vez, na ordem dos pedidos, em 240,6 s no total.

| Posições | Cálculo | Pico de memória do serviço |
|---:|---:|---:|
| 1.000 | 3,2 s | 115 MB |
| 5.000 | 22,7 s | 243 MB |
| 15.000 | 106,6 s | 556 MB |
| 15.000 | 107,2 s | 576 MB |

- Mensagem do último pedido: "Sua visão geral está na fila do cálculo, com 3 cálculos na frente.
  Depois, leva cerca de 2 minutos."
- **API ao mesmo tempo:** 467 consultas à Visão geral (já calculada) de outro espaço durante os
  cálculos: mediana 15 ms, p95 20 ms, máximo 110 ms. O cálculo não deixa a API lenta.
- A memória não soma entre os espaços (um por vez): o pico ficou no tamanho do maior espaço.
  Com o limite de 1,5 GB do serviço há folga para uns 35–40 mil posições por espaço (estimativa
  linear; medir antes de aceitar um cliente desse tamanho).

## O que isso diz sobre capacidade

- Tempo de espera no pior caso ≈ soma dos cálculos na frente. Ex.: 10 clientes de 15 mil posições
  importando no mesmo minuto → o último espera ~18 min. Clientes de 2–5 mil posições: segundos.
- O cálculo só acontece depois de importação ou mudança de regra; navegar lê o resultado guardado.
- Se a espera começar a incomodar: (1) deixar o motor mais rápido; (2) 2 cálculos por vez
  (cabe na memória: 2 × ~0,6 GB); (3) VPS maior. Nessa ordem.
