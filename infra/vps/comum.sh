# shellcheck shell=bash disable=SC2034
# (SC2034: as variáveis daqui são usadas pelos scripts que carregam este arquivo.)
# Funções comuns dos scripts da VPS. Use com: source "$(dirname "$0")/comum.sh"
set -euo pipefail

APP="${AGRO_APP_DIR:-/srv/agro-mro/app}"   # clone do repositório (com o .env na raiz)
BASE="$(dirname "$APP")"                   # /srv/agro-mro
BACKUPS="$BASE/backups"
UPLOADS="$BASE/uploads"
ESTADO="$BASE/estado"                      # anotações que o painel da equipe lê (sem segredo nem dado)
DC="$APP/infra/vps/dc"
IMAGEM_API="agro-mro-api:local"
# Imagem do build do front. Node 22 como o CI (.github/workflows/ci.yml), tag exata.
IMAGEM_NODE="node:22.23.5-bookworm-slim"
R2_REMOTE="r2"            # bucket do backup (leitura e escrita)
R2_FOTOS_REMOTE="r2fotos" # bucket das fotos, SÓ LEITURA (backup das fotos no modo r2)

log() { printf '%s %s\n' "$(date -u +%H:%M:%SZ)" "$*" >&2; }
die() { printf 'ERRO: %s\n' "$*" >&2; exit 1; }

# ler_env NOME -> valor da variável NOME no .env (vazio se não houver). Não exporta nada.
# Use só para valores que NÃO são segredo (DOMINIO, BRANCH_DEPLOY, AGE_RECIPIENT, R2_BUCKET).
ler_env() {
  local linha
  linha="$(grep -m1 -E "^$1=" "$APP/.env" 2>/dev/null || true)"
  printf '%s' "${linha#*=}"
}

# id do container do postgres de produção, exigindo que esteja "healthy".
pg_container_prod() {
  local cid estado
  cid="$("$DC" ps -q postgres 2>/dev/null || true)"
  [ -n "$cid" ] || die "o postgres de produção não está rodando (infra/vps/dc up -d postgres)"
  estado="$(docker inspect -f '{{.State.Health.Status}}' "$cid")"
  [ "$estado" = "healthy" ] || die "o postgres está '$estado', não 'healthy'"
  printf '%s' "$cid"
}

# Prepara o ambiente para reusar scripts/lib/pg.sh com o compose de produção.
usar_pg_de_producao() {
  export COMPOSE_FILE_DEV="$APP/infra/docker-compose.prod.yml"
  PG_CONTAINER="$(pg_container_prod)"
  export PG_CONTAINER
}

# Conta os arquivos da pasta das fotos como o UID da API (a pasta é 750, dono 10001).
contar_fotos_producao() {
  docker run --rm --network none --user 10001:10001 -v "$UPLOADS:/u:ro" "$IMAGEM_API" \
    sh -c 'find /u -type f | wc -l'
}
