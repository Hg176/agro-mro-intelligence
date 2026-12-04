#!/usr/bin/env bash
# Backup do Agro MRO na VPS: banco (pg_dump -Fc) + fotos (tar.gz), nesta ordem.
#
#   infra/vps/backup_diario.sh                     # motivo "diario" (o timer do systemd usa este)
#   infra/vps/backup_diario.sh --motivo pre-deploy # o deploy.sh chama assim antes de migrar
#
# - Banco primeiro, fotos depois (docs/operacao/backup-restauracao.md: não pode sobrar registro
#   sem arquivo). O dump reusa scripts/db_backup.sh (não há outro pg_dump aqui).
# - Arquivos em /srv/agro-mro/backups/AAAA-MM-DD/ (UTC), com SHA256SUMS. Modo 600/700.
# - Apaga as pastas locais com mais de 7 dias.
# - R2: se existir o remote "r2" no rclone do deploy E AGE_RECIPIENT no .env, criptografa com age
#   e envia (rclone copy + rclone check). Senão, só registra "R2 ainda não configurado".
# - Só grava /srv/agro-mro/backups/ULTIMO_OK quando TUDO deu certo.
# Falhou qualquer passo: sai != 0, sem nova tentativa automática.
set -euo pipefail
VPS="$(cd "$(dirname "$0")" && pwd)"
source "$VPS/comum.sh"

MOTIVO="diario"
while [ $# -gt 0 ]; do
  case "$1" in
    --motivo) MOTIVO="${2:?--motivo precisa de um valor}"; shift 2 ;;
    *) die "argumento desconhecido: $1 (uso: backup_diario.sh [--motivo X])" ;;
  esac
done
[[ "$MOTIVO" =~ ^[a-z0-9-]{1,32}$ ]] || die "motivo inválido (só a-z, 0-9 e '-')"

umask 077
mkdir -p "$BACKUPS"

# Um backup por vez (o timer e o deploy podem coincidir).
exec 9>"$BACKUPS/.trava"
flock -n 9 || die "outro backup está rodando (trava $BACKUPS/.trava)"

DIA="$(date -u +%F)"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DEST="$BACKUPS/$DIA"
mkdir -p "$DEST"
DUMP="$DEST/agro_mro_${STAMP}_${MOTIVO}.dump"
FOTOS="$DEST/uploads_${STAMP}_${MOTIVO}.tar.gz"

log "backup ($MOTIVO): início -> $DEST"

# 1) Banco
usar_pg_de_producao
"$APP/scripts/db_backup.sh" agro_mro "$DUMP" >/dev/null

# 2) Fotos, lidas como o UID da API (a pasta é 750, dono 10001). .partial até terminar.
trap 'rm -f "$FOTOS.partial"' EXIT
docker run --rm --network none --user 10001:10001 -v "$UPLOADS:/u:ro" "$IMAGEM_API" \
  tar -C /u -czf - . > "$FOTOS.partial"
gzip -t "$FOTOS.partial" || die "o tar.gz das fotos não passou no teste do gzip"
mv "$FOTOS.partial" "$FOTOS"
trap - EXIT
log "backup: fotos ok ($(stat -c %s "$FOTOS") bytes, $(contar_fotos_producao | tr -d ' ') arquivo(s) na origem)"

# 3) Somas de conferência (acumula os backups do dia no mesmo SHA256SUMS)
( cd "$DEST" && sha256sum "$(basename "$DUMP")" "$(basename "$FOTOS")" >> SHA256SUMS )
( cd "$DEST" && grep -F -e "$(basename "$DUMP")" -e "$(basename "$FOTOS")" SHA256SUMS | sha256sum -c --quiet - ) \
  || die "SHA256SUMS não confere logo depois de gravar"

# 4) Retenção local: apaga pastas AAAA-MM-DD com mais de 7 dias (pelo nome, em UTC).
LIMITE="$(date -u -d '7 days ago' +%F)"
for d in "$BACKUPS"/[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]; do
  [ -d "$d" ] || continue
  nome="$(basename "$d")"
  if [[ "$nome" < "$LIMITE" ]]; then
    rm -rf -- "$d"
    log "backup: retenção apagou $nome"
  fi
done

# 5) Cópia externa criptografada (Cloudflare R2), se configurada.
AGE_RECIPIENT="$(ler_env AGE_RECIPIENT)"
R2_BUCKET="$(ler_env R2_BUCKET)"; R2_BUCKET="${R2_BUCKET:-agro-mro-backups}"
if command -v rclone >/dev/null && rclone listremotes 2>/dev/null | grep -qx "$R2_REMOTE:" \
   && [[ "$AGE_RECIPIENT" == age1* ]]; then
  ENVIO="$(mktemp -d "$DEST/.r2.XXXXXX")"
  trap 'rm -rf "$ENVIO"' EXIT
  for f in "$DUMP" "$FOTOS"; do
    age -r "$AGE_RECIPIENT" -o "$ENVIO/$(basename "$f").age" "$f"
  done
  # As somas são do conteúdo em claro: servem para conferir depois de descriptografar.
  grep -F -e "$(basename "$DUMP")" -e "$(basename "$FOTOS")" "$DEST/SHA256SUMS" \
    > "$ENVIO/SHA256SUMS_${STAMP}_${MOTIVO}"
  ALVO="$R2_REMOTE:$R2_BUCKET/$DIA"
  rclone copy --no-traverse "$ENVIO" "$ALVO"
  rclone check --one-way "$ENVIO" "$ALVO" || die "rclone check: o R2 não confere com o enviado"
  rm -rf "$ENVIO"; trap - EXIT
  log "backup: R2 ok ($ALVO)"
else
  log "backup: R2 ainda não configurado (só cópia local)"
fi

date -u +%Y-%m-%dT%H:%M:%SZ > "$BACKUPS/ULTIMO_OK.novo"
echo "motivo=$MOTIVO pasta=$DIA" >> "$BACKUPS/ULTIMO_OK.novo"
mv "$BACKUPS/ULTIMO_OK.novo" "$BACKUPS/ULTIMO_OK"
log "backup ($MOTIVO): OK -> $(basename "$DUMP"), $(basename "$FOTOS")"
