#!/usr/bin/env bash
# Gera o .env do servidor (/srv/agro-mro/app/.env). Roda NA VPS, como deploy, UMA vez:
#
#   bash infra/vps/gerar_env.sh srv2231099.hstgr.cloud
#
# - Recusa se o .env já existir (não sobrescreve senha de banco em uso).
# - As três senhas saem de "openssl rand -hex 24" e vão direto para o arquivo.
# - Grava com umask 077 (modo 600) e NUNCA imprime valor: só os nomes gerados.
# Para trocar de domínio depois, edite DOMINIO e APP_ORIGENS à mão (docs/operacao/vps.md).
set -euo pipefail

APP="${AGRO_APP_DIR:-/srv/agro-mro/app}"
ENV_FILE="$APP/.env"
DOMINIO="${1:?uso: gerar_env.sh <dominio>   (ex.: srv2231099.hstgr.cloud)}"

die() { printf 'ERRO: %s\n' "$*" >&2; exit 1; }

[[ "$DOMINIO" =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$ ]] \
  || die "domínio inválido (só letras minúsculas, números, '-' e '.')"
[ -d "$APP" ] || die "pasta $APP não existe (clone o repositório antes)"
[ ! -e "$ENV_FILE" ] || die "$ENV_FILE já existe; não sobrescrevo (senhas em uso). Veja docs/operacao/vps.md"
command -v openssl >/dev/null || die "openssl não encontrado"

umask 077
senha() { openssl rand -hex 24; }
SUPER="$(senha)"; OWNER="$(senha)"; APPPW="$(senha)"

TMP="$(mktemp "$APP/.env.novo.XXXXXX")"
trap 'rm -f "$TMP"' EXIT
cat > "$TMP" <<EOF
# Gerado por infra/vps/gerar_env.sh em $(date -u +%Y-%m-%dT%H:%M:%SZ). Modelo: infra/vps/env.prod.example
POSTGRES_USER=postgres
POSTGRES_PASSWORD=$SUPER
AGRO_OWNER_PASSWORD=$OWNER
AGRO_APP_PASSWORD=$APPPW
APP_ENV=prod
DATABASE_URL=postgresql+psycopg://agro_app:$APPPW@postgres:5432/agro_mro
DATABASE_URL_MIGRATIONS=postgresql+psycopg://agro_owner:$OWNER@postgres:5432/agro_mro
APP_ORIGENS=https://$DOMINIO
DOMINIO=$DOMINIO
BRANCH_DEPLOY=main
# AGE_RECIPIENT=age1...   (V-10, chave pública do age)
# R2_BUCKET=agro-mro-backups
EOF
unset SUPER OWNER APPPW
chmod 600 "$TMP"
mv "$TMP" "$ENV_FILE"
trap - EXIT

echo "gerado: $(grep -Ev '^(#|$)' "$ENV_FILE" | cut -d= -f1 | tr '\n' ' ')"
echo "arquivo: $ENV_FILE ($(stat -c '%a %U' "$ENV_FILE"))"
