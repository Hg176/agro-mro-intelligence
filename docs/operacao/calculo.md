# Serviço de cálculo da Visão geral (fila no Postgres)

Desde 16/12/2026 a Visão geral não é calculada dentro da API em produção. A API só anota o
pedido na tabela `calculo_fila` (migração 0011) e o serviço `calculo` do compose
(`python -m app.calculo.worker`, mesma imagem da API) calcula **um espaço por vez**.

## Por quê

Em 15/12 um espaço com 15,6 mil posições ficou preso em "Calculando": o cálculo rodava dentro da
API (1 processo, 1 GB) e passava do limite de memória; o contêiner era morto
(`Memory cgroup out of memory` no `dmesg`), o GET seguinte agendava de novo e o ciclo se repetia.
O PR #38 cortou a memória do cálculo (pico +1,7 GB → +0,3 GB). A fila resolve o resto:

- o site não cai por causa de cálculo (se o `calculo` ficar sem memória, só ele reinicia);
- a memória fica a de um cálculo, por mais clientes que importem juntos;
- a API não disputa CPU com o cálculo;
- pedido não se perde quando o processo reinicia (fica na tabela).

Por que Postgres e não Redis/Celery: mesmo motivo da fila de e-mail (`app/correio/fila.py`):
nada novo para instalar, vigiar, fazer backup ou pagar; o volume é pequeno.

## Como funciona

- Uma linha por espaço. Estados: `pendente` → `calculando` → `pronto` | `falhou`.
- Quem pede: a confirmação de uma carga, mudança de nível de serviço e qualquer GET que não acha a
  leitura da versão atual (`/visao-geral`, Materiais, Planejamento, Regras). Pedir de novo não
  duplica nem tira o lugar na fila.
- A tela mostra "Calculando…" com a estimativa; com fila, "está na fila do cálculo, com N espaços
  na frente". Só a contagem: nada de outro espaço aparece.
- Desde o PR #42 o 202 traz também `etapa` (`fila` | `calculando` | `falhou`), `a_frente`,
  `estimativa_s` e `decorrido_s` (segundos desde o início do cálculo, só na fila). A tela usa isso
  no cartão "Preparando a sua visão geral": três etapas e uma trilha de quatro trechos que fecham
  em saltos (10%, 45% e 80% da estimativa; o último fica até a tela trocar), sem porcentagem nem
  contagem regressiva. No mock:
  `?visao=fila` e `?visao=lento`.
- Falha (exceção) ou serviço morto no meio: tenta de novo em 1 e 5 min, no máximo 3 tentativas;
  depois `falhou` e a tela diz "Não conseguimos calcular… fale com o suporte". Um pedido novo
  reabre com dados novos ou depois de 30 min. Repetir é seguro: o cálculo só lê os dados e grava o
  cache da Visão geral (não é escrita incerta).
- "Morreu no meio" = `calculando` há mais de 1 min sem ninguém segurando a trava da Visão geral
  daquele espaço (a conexão caiu, a trava soltou).

No PC e nos testes, `CALCULO_NA_FILA` fica desligado e o cálculo roda na própria API, em segundo
plano, como antes. Para testar a fila no PC: `CALCULO_NA_FILA=true` no `.env` e, em `backend/`,
`../.venv/Scripts/python.exe -m app.calculo.worker` num terminal à parte.

## Na VPS (como deploy)

```
cd /srv/agro-mro/app
infra/vps/dc ps calculo                      # Up (healthy)
infra/vps/dc logs --since 1h calculo         # "visão geral calculada" com duracao_ms
```

Fila e memória agora (ids de espaço, estados e tempos; nenhum dado de cliente):

```
infra/vps/fila_calculo.sh              # uma vez
watch -n 3 infra/vps/fila_calculo.sh   # acompanhando (Ctrl+C para sair)
```

Espaço de teste (ex.: teste de carga) apagado inteiro, sem e-mail, confirmando pelo nome:

```
infra/vps/dc run --rm -T --no-deps api python -m app.cli apagar-espaco --workspace-id N --confirmar-nome "Nome exato"
```

O `deploy.sh` sobe `postgres api calculo`. O `docker stop` espera até 120 s o cálculo em
andamento terminar; passou disso, o pedido é retomado como interrompido.

Memória: API 1 GB, `calculo` 1,5 GB (VPS com 8 GB). Se um espaço passar de 1,5 GB, o `dmesg` mostra
`Killed process ... (python)` e a linha termina em `falhou` com `last_error = interrompido`.

## Teste de carga

`tools/sintetico/medir_fila.py` cria espaços sintéticos de vários tamanhos num banco de teste,
pede todos de uma vez e roda o serviço, medindo o tempo e o pico de memória de cada cálculo.
Resultados em `docs/operacao/calculo-carga.md`.
