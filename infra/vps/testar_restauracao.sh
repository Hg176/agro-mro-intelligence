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
#   1. confere o SHA256SUMS do dump escolhido (o mais recente da pasta) e do tar.gz dos arquivos,
#      quando houver (backup sem R2, ou anterior ao incremental de 14/12/2026);
#   2. restaura o dump em agro_mro_restore_check (scripts/db_restore.sh);
#   3. compara a contagem de linhas de TODAS as tabelas com a produção. A produção pode ter
#      crescido depois do backup: produção com MAIS linhas é aviso; com MENOS é erro;
#   4. arquivos: TODA chave que o banco restaurado cita (fotos, miniaturas e planilhas guardadas)
#      tem de existir no backup (registro sem arquivo = erro). Com tar.gz: extrai e confere.
#      Do R2 (incremental): lista "arquivos/" e "fotos/" do bucket, confere as chaves e baixa uma
#      AMOSTRA (RESTAURACAO_AMOSTRA, padrão 20), descriptografa e compara o sha256 com o banco;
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
  # Só o backup mais recente do dia (dump e, nos antigos, o tar.gz): menos para descriptografar.
  ULTIMO_R2="$(ls -1 "$TMP_R2"/agro_mro_*.dump.age 2>/dev/null | sort | tail -1 || true)"
  [ -n "$ULTIMO_R2" ] || die "nenhum dump em $DIA_R2"
  SUF_R2="$(basename "$ULTIMO_R2" .dump.age)"; SUF_R2="${SUF_R2#agro_mro_}"
  for f in "$TMP_R2"/*.age; do
    case "$(basename "$f")" in *"$SUF_R2"*) ;; *) rm -f "$f"; continue ;; esac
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
NOMES=("$(basename "$DUMP")")
if [ -f "$FOTOS" ]; then
  NOMES+=("$(basename "$FOTOS")")
  log "backup escolhido: $(basename "$PASTA")/$(basename "$DUMP") + $(basename "$FOTOS")"
else
  FOTOS=""
  log "backup escolhido: $(basename "$PASTA")/$(basename "$DUMP") (arquivos no R2, incremental)"
fi

# --- 1) Somas ---------------------------------------------------------------------------------
PADROES=(); for n in "${NOMES[@]}"; do PADROES+=(-e " $n"); done
( cd "$PASTA" && grep -F "${PADROES[@]}" SHA256SUMS | sha256sum -c - ) || die "SHA256SUMS não confere"
[ "$(cd "$PASTA" && grep -cF "${PADROES[@]}" SHA256SUMS)" = "${#NOMES[@]}" ] \
  || die "SHA256SUMS não tem as ${#NOMES[@]} linha(s) esperadas"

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

# --- 4) Arquivos ---------------------------------------------------------------------------------
# Chaves que o banco RESTAURADO cita, com o sha256 quando o banco guarda o do arquivo gravado.
# Planilha confirmada da demonstração não tem arquivo (apagado depois da carga, de propósito).
read -r -d '' SQL_CHAVES <<'SQL' || true
SELECT storage_key, sha256 FROM material_images
UNION ALL SELECT thumb_key, '' FROM material_images
UNION ALL SELECT f.storage_key, f.sha256 FROM import_files f JOIN workspaces w ON w.id = f.workspace_id
 WHERE NOT (f.estado = 'confirmado' AND w.plan_state = 'demonstracao')
ORDER BY 1;
SQL
TMP_FOTOS="$(mktemp -d "$BACKUPS/.teste-fotos.XXXXXX")"
psql_as "$PG_SUPERUSER" "$ALVO_DB" -At -F '|' -c "$SQL_CHAVES" | tr -d '\r' > "$TMP_FOTOS/.chaves"
N_CHAVES="$(wc -l < "$TMP_FOTOS/.chaves" | tr -d ' ')"
faltam_no_backup() { # lista de chaves presentes (arquivo) -> imprime as que o banco cita e não estão lá
  cut -d'|' -f1 "$TMP_FOTOS/.chaves" | LC_ALL=C sort -u | LC_ALL=C comm -23 - <(LC_ALL=C sort -u "$1")
}
FALTAM=0
if [ -n "$FOTOS" ]; then
  mkdir -p "$TMP_FOTOS/x"; tar -xzf "$FOTOS" -C "$TMP_FOTOS/x"
  ( cd "$TMP_FOTOS/x" && find . -type f -printf '%P\n' ) > "$TMP_FOTOS/.presentes"
  N_BACKUP="$(wc -l < "$TMP_FOTOS/.presentes" | tr -d ' ')"
  FALTAM="$(faltam_no_backup "$TMP_FOTOS/.presentes" | wc -l | tr -d ' ')"
  N_PROD="$(contar_fotos_producao | tr -d ' ')"
  compara "(arquivos em uploads/)" "$N_PROD" "$N_BACKUP"
elif [ "$DO_R2" = "1" ]; then
  # Incremental: arquivos/ (UPLOAD_DIR) e fotos/ (bucket das fotos). Os .age que o banco cita
  # podem estar em qualquer um dos dois (fotos migradas do disco para o R2).
  { rclone lsf -R --files-only "$R2_REMOTE:$R2_BUCKET/arquivos" 2>/dev/null || true
    rclone lsf -R --files-only "$R2_REMOTE:$R2_BUCKET/fotos" 2>/dev/null || true; } \
    | sed 's/\.age$//' > "$TMP_FOTOS/.presentes"
  FALTAM="$(faltam_no_backup "$TMP_FOTOS/.presentes" | wc -l | tr -d ' ')"
  # Amostra: baixa, descriptografa e confere o sha256 (fotos completas e planilhas).
  AMOSTRA="${RESTAURACAO_AMOSTRA:-20}"
  [[ "$AMOSTRA" =~ ^[0-9]{1,5}$ ]] || die "RESTAURACAO_AMOSTRA inválida"
  CONFERIDOS=0
  while IFS='|' read -r k sha; do
    [ -n "$k" ] && [ -n "$sha" ] || continue
    for pref in arquivos fotos; do
      if rclone copyto "$R2_REMOTE:$R2_BUCKET/$pref/$k.age" "$TMP_FOTOS/amostra.age" 2>/dev/null; then
        age -d -i "$CHAVE_DIR/chave" -o "$TMP_FOTOS/amostra" "$TMP_FOTOS/amostra.age" \
          || die "não consegui descriptografar $pref/$k.age"
        [ "$(sha256sum < "$TMP_FOTOS/amostra" | cut -d' ' -f1)" = "$sha" ] || die "sha256 não confere: $k"
        CONFERIDOS=$((CONFERIDOS+1)); rm -f "$TMP_FOTOS/amostra" "$TMP_FOTOS/amostra.age"
        break
      fi
    done
  done < <(grep -v '|$' "$TMP_FOTOS/.chaves" | shuf -n "$AMOSTRA" || true)
  log "arquivos: $CONFERIDOS arquivo(s) da amostra baixados, descriptografados e com sha256 conferido"
else
  echo "aviso: este backup não tem tar.gz dos arquivos (ficam no R2): rode com --do-r2 para conferir."
  AVISOS=$((AVISOS+1)); FALTAM="-"
fi
if [ "$FALTAM" != "-" ]; then
  if [ "$FALTAM" -gt 0 ]; then
    printf '%-45s %12s %12s  %s\n' "(arquivos citados pelo banco)" "$N_CHAVES" "$((N_CHAVES-FALTAM))" "ERRO: $FALTAM sem arquivo no backup"
    ERROS=$((ERROS+1))
  else
    printf '%-45s %12s %12s  %s\n' "(arquivos citados pelo banco)" "$N_CHAVES" "$N_CHAVES" "todos no backup"
  fi
fi

echo
if [ "$ERROS" -gt 0 ]; then
  echo "restauração: FALHOU — $ERROS erro(s), $AVISOS aviso(s)."
  exit 1
fi
if [ "$FALTAM" = "-" ]; then
  echo "restauração: OK — $(wc -l <<<"$REST" | tr -d ' ') tabela(s) conferidas (arquivos: só com --do-r2); $AVISOS aviso(s)."
else
  echo "restauração: OK — $(wc -l <<<"$REST" | tr -d ' ') tabela(s) e os arquivos conferidos; $AVISOS aviso(s)."
fi
