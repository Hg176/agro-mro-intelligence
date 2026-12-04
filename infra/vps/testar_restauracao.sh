#!/usr/bin/env bash
# Teste de restauração de um backup da VPS (rodar como deploy; uma vez por mês no mínimo).
#
#   infra/vps/testar_restauracao.sh                       # backup local mais recente
#   infra/vps/testar_restauracao.sh /srv/agro-mro/backups/2026-12-03
#
#   # Do R2 (V-10). A chave PRIVADA do age fica com o Hugo: ele roda NO PC DELE, mandando a
#   # chave pelo stdin do ssh. Ela vive só em /dev/shm (memória) e é apagada no fim.
#   ssh agro-deploy /srv/agro-mro/app/infra/vps/testar_restauracao.sh --do-r2 [AAAA-MM-DD] < agro-backup.key
#
# O que faz:
#   1. confere o SHA256SUMS do dump e do tar.gz escolhidos (o par mais recente da pasta);
#   2. restaura o dump em agro_mro_restore_check (scripts/db_restore.sh);
#   3. compara a contagem de linhas de TODAS as tabelas com a produção. A produção pode ter
#      crescido depois do backup: produção com MAIS linhas é aviso; com MENOS é erro;
#   4. extrai as fotos numa pasta temporária e compara a quantidade de arquivos (mesma regra);
#   5. apaga o banco de prova e as pastas temporárias no fim, TAMBÉM se algo falhar.
set -euo pipefail
VPS="$(cd "$(dirname "$0")" && pwd)"
source "$VPS/comum.sh"

ALVO_DB="agro_mro_restore_check"
DO_R2=0; PASTA=""; DIA_R2=""
while [ $# -gt 0 ]; do
  case "$1" in
    --do-r2) DO_R2=1; shift; if [ $# -gt 0 ] && [[ "$1" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]]; then DIA_R2="$1"; shift; fi ;;
    -*) die "opção desconhecida: $1" ;;
    *) PASTA="$1"; shift ;;
  esac
done

TMP_FOTOS=""; TMP_R2=""; CHAVE_DIR=""; DB_CRIADO=0
limpar() {
  local s=$?
  if [ "$DB_CRIADO" = "1" ]; then
    if psql_as "$PG_SUPERUSER" postgres -c "DROP DATABASE IF EXISTS \"$ALVO_DB\" WITH (FORCE)" >/dev/null 2>&1; then
      restou="$(psql_val "$PG_SUPERUSER" postgres "SELECT count(*) FROM pg_database WHERE datname = '$ALVO_DB'" 2>/dev/null | tr -d '\r' || echo '?')"
      log "limpeza: banco de prova $ALVO_DB apagado (restam: $restou)"
    else
      log "limpeza: AVISO: não consegui apagar $ALVO_DB; apague à mão (docs/operacao/vps.md)"
    fi
  fi
  [ -n "$TMP_FOTOS" ] && rm -rf -- "$TMP_FOTOS"
  [ -n "$TMP_R2" ] && rm -rf -- "$TMP_R2"
  if [ -n "$CHAVE_DIR" ]; then shred -u "$CHAVE_DIR"/* 2>/dev/null || true; rm -rf -- "$CHAVE_DIR"; log "limpeza: chave do age apagada da memória"; fi
  [ -n "$TMP_FOTOS$TMP_R2" ] && log "limpeza: pastas temporárias apagadas"
  exit $s
}
trap limpar EXIT

umask 077
usar_pg_de_producao
# shellcheck source=../../scripts/lib/pg.sh
source "$APP/scripts/lib/pg.sh"

# --- Origem do backup ---------------------------------------------------------------------
if [ "$DO_R2" = "1" ]; then
  command -v age >/dev/null || die "age não instalado"
  rclone listremotes 2>/dev/null | grep -qx "$R2_REMOTE:" || die "remote rclone '$R2_REMOTE' não configurado"
  [ ! -t 0 ] || die "mande a chave privada do age pelo stdin (veja o cabeçalho deste script)"
  CHAVE_DIR="$(mktemp -d /dev/shm/agro-age.XXXXXX)"
  cat > "$CHAVE_DIR/chave"
  grep -q '^AGE-SECRET-KEY-' "$CHAVE_DIR/chave" || die "o stdin não parece uma chave do age"
  R2_BUCKET="$(ler_env R2_BUCKET)"; R2_BUCKET="${R2_BUCKET:-agro-mro-backups}"
  if [ -z "$DIA_R2" ]; then
    DIA_R2="$(rclone lsf --dirs-only "$R2_REMOTE:$R2_BUCKET" | tr -d '/' | grep -E '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' | sort | tail -1)"
    [ -n "$DIA_R2" ] || die "nenhuma pasta de backup no R2"
  fi
  TMP_R2="$(mktemp -d "$BACKUPS/.teste-r2.XXXXXX")"
  log "R2: baixando $R2_BUCKET/$DIA_R2"
  rclone copy "$R2_REMOTE:$R2_BUCKET/$DIA_R2" "$TMP_R2"
  for f in "$TMP_R2"/*.age; do
    [ -e "$f" ] || die "nenhum arquivo .age em $DIA_R2"
    age -d -i "$CHAVE_DIR/chave" -o "${f%.age}" "$f"; rm -f "$f"
  done
  cat "$TMP_R2"/SHA256SUMS_* > "$TMP_R2/SHA256SUMS"
  PASTA="$TMP_R2"
fi

if [ -z "$PASTA" ]; then
  PASTA="$(ls -1d "$BACKUPS"/[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9] 2>/dev/null | sort | tail -1 || true)"
  [ -n "$PASTA" ] || die "nenhum backup em $BACKUPS"
fi
[ -d "$PASTA" ] || die "pasta não encontrada: $PASTA"

DUMP="$(ls -1 "$PASTA"/agro_mro_*.dump 2>/dev/null | sort | tail -1 || true)"
[ -n "$DUMP" ] || die "nenhum dump em $PASTA"
SUFIXO="$(basename "$DUMP" .dump)"; SUFIXO="${SUFIXO#agro_mro_}"
FOTOS="$PASTA/uploads_${SUFIXO}.tar.gz"
[ -f "$FOTOS" ] || die "tar.gz das fotos do mesmo backup não encontrado: $(basename "$FOTOS")"
log "backup escolhido: $(basename "$PASTA")/$(basename "$DUMP") + $(basename "$FOTOS")"

# --- 1) Somas ---------------------------------------------------------------------------------
( cd "$PASTA" && grep -F -e " $(basename "$DUMP")" -e " $(basename "$FOTOS")" SHA256SUMS | sha256sum -c - ) \
  || die "SHA256SUMS não confere"
[ "$(cd "$PASTA" && grep -cF -e " $(basename "$DUMP")" -e " $(basename "$FOTOS")" SHA256SUMS)" = "2" ] \
  || die "SHA256SUMS não tem as duas linhas (dump e fotos)"

# --- 2) Restaura -------------------------------------------------------------------------------
DB_CRIADO=1
DROP_EXISTING=1 "$APP/scripts/db_restore.sh" "$DUMP" "$ALVO_DB"

# --- 3) Contagem por tabela -------------------------------------------------------------------
read -r -d '' SQL_CONTAGEM <<'SQL' || true
SELECT format('%I.%I', n.nspname, c.relname),
       (xpath('/row/n/text()', query_to_xml(
          format('SELECT count(*) AS n FROM %I.%I', n.nspname, c.relname), false, true, '')))[1]::text
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE c.relkind IN ('r', 'p')
   AND n.nspname NOT IN ('pg_catalog', 'information_schema')
   AND n.nspname NOT LIKE 'pg\_toast%'
 ORDER BY 1;
SQL
contagem() { psql_as "$PG_SUPERUSER" "$1" -At -F '|' -c "$SQL_CONTAGEM" | tr -d '\r'; }
PROD="$(contagem agro_mro)"
REST="$(contagem "$ALVO_DB")"
[ -n "$REST" ] || die "o banco restaurado não tem nenhuma tabela"

ERROS=0; AVISOS=0
echo
printf '%-45s %12s %12s  %s\n' "tabela" "produção" "restaurado" "situação"
compara() { # nome, n_producao, n_restaurado
  local st="igual"
  if [ "$2" = "-" ] || [ "$3" = "-" ]; then st="ERRO: ausente"; ERROS=$((ERROS+1))
  elif [ "$2" -lt "$3" ]; then st="ERRO: produção tem MENOS"; ERROS=$((ERROS+1))
  elif [ "$2" -gt "$3" ]; then st="aviso: produção cresceu (+$(( $2 - $3 )))"; AVISOS=$((AVISOS+1)); fi
  printf '%-45s %12s %12s  %s\n' "$1" "$2" "$3" "$st"
}
while IFS='|' read -r t n; do
  [ -n "$t" ] || continue
  r="$(grep -F -- "$t|" <<<"$REST" | head -1 | cut -d'|' -f2 || true)"
  compara "$t" "$n" "${r:--}"
done <<<"$PROD"
while IFS='|' read -r t r; do
  [ -n "$t" ] || continue
  grep -qF -- "$t|" <<<"$PROD" || compara "$t" "-" "$r"
done <<<"$REST"

# --- 4) Fotos ----------------------------------------------------------------------------------
TMP_FOTOS="$(mktemp -d "$BACKUPS/.teste-fotos.XXXXXX")"
tar -xzf "$FOTOS" -C "$TMP_FOTOS"
N_BACKUP="$(find "$TMP_FOTOS" -type f | wc -l | tr -d ' ')"
N_PROD="$(contar_fotos_producao | tr -d ' ')"
compara "(fotos: arquivos em uploads/)" "$N_PROD" "$N_BACKUP"

echo
if [ "$ERROS" -gt 0 ]; then
  echo "restauração: FALHOU — $ERROS erro(s), $AVISOS aviso(s)."
  exit 1
fi
echo "restauração: OK — $(wc -l <<<"$REST" | tr -d ' ') tabela(s) e as fotos conferidas; $AVISOS aviso(s)."
