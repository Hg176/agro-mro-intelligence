#!/usr/bin/env bash
# Fila de cálculo da Visão geral + memória da API e do serviço de cálculo (rodar como deploy).
# Só ids de espaço, estados e tempos: nenhum dado de cliente. Só leitura.
#
#   infra/vps/fila_calculo.sh             # uma vez
#   watch -n 3 infra/vps/fila_calculo.sh  # acompanhando (Ctrl+C para sair)
#
# Guia: docs/operacao/calculo.md
set -euo pipefail
VPS="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=comum.sh
source "$VPS/comum.sh"

cid="$(pg_container_prod)"
docker exec -i "$cid" sh -c 'psql -U "$POSTGRES_USER" -d agro_mro -X -q -P pager=off' <<'SQL'
SELECT workspace_id AS espaco, status AS estado, attempts AS tentativas,
       to_char(requested_at AT TIME ZONE 'America/Cuiaba', 'HH24:MI:SS') AS pedido,
       to_char(started_at AT TIME ZONE 'America/Cuiaba', 'HH24:MI:SS') AS inicio,
       CASE WHEN status = 'calculando' THEN round(extract(epoch FROM now() - started_at)) || ' s (rodando)'
            WHEN duration_ms IS NOT NULL THEN round(duration_ms / 1000.0, 1) || ' s' END AS calculo,
       last_error AS erro
FROM calculo_fila
WHERE updated_at > now() - interval '6 hours' OR status IN ('pendente', 'calculando')
ORDER BY requested_at;
SQL
# shellcheck disable=SC2046 # um id por palavra
docker stats --no-stream --format 'table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}' \
  $("$DC" ps -q api calculo)
