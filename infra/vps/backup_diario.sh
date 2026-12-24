#!/usr/bin/env bash
# Backup do Agro MRO na VPS: banco (pg_dump -Fc) + arquivos (planilhas e fotos), nesta ordem.
#
#   infra/vps/backup_diario.sh                     # motivo "diario" (o timer do systemd usa este)
#   infra/vps/backup_diario.sh --motivo pre-deploy # o deploy.sh chama assim antes de migrar
#
# - Banco primeiro, arquivos depois (docs/operacao/backup-restauracao.md: não pode sobrar registro
#   sem arquivo). O dump reusa scripts/db_backup.sh (não há outro pg_dump aqui).
# - Dump em /srv/agro-mro/backups/AAAA-MM-DD/ (UTC), com SHA256SUMS. Modo 600/700. As pastas
#   locais com mais de 7 dias são apagadas.
# - R2 configurado (remote "r2" no rclone do deploy E AGE_RECIPIENT no .env):
#   * o dump vai criptografado com age para "AAAA-MM-DD/" no bucket (rclone copy + check);
#   * ARQUIVOS EM MODO INCREMENTAL (14/12/2026): cada arquivo de UPLOAD_DIR (planilhas guardadas e,
#     no modo disco, as fotos) vira "arquivos/<chave>.age" UMA vez só. Os nomes têm uuid e nunca
#     são regravados, então o que já está no bucket não sobe de novo. O que sumiu da VPS vai para
#     "apagados/AAAA-MM-DD/arquivos/" e sai depois de R2_RETENCAO_DIAS;
#   * fotos no R2 (FOTOS_ARMAZENAMENTO=r2): o mesmo, lendo o bucket das fotos pelo remote
#     "r2fotos" (token SÓ DE LEITURA, infra/vps/configurar_r2.sh --fotos), para "fotos/<chave>.age";
#   * retenção: pastas AAAA-MM-DD e apagados/AAAA-MM-DD com mais de R2_RETENCAO_DIAS (padrão 30,
#     guardando sempre as 7 pastas de dump mais recentes);
#   * alerta: sai com código 3 se o bucket do backup passar de R2_ALERTA_GB (padrão 8).
# - R2 NÃO configurado: os arquivos vão num tar.gz completo ao lado do dump (como antes).
# - Só grava /srv/agro-mro/backups/ULTIMO_OK quando TUDO deu certo, com cópia em
#   /srv/agro-mro/estado/backup (o que o painel da equipe lê).
# Falhou qualquer passo: sai != 0, sem nova tentativa automática. Rodar de novo é seguro: o
# incremental compara o que existe dos dois lados.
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
FOTOS="$DEST/uploads_${STAMP}_${MOTIVO}.tar.gz"   # só sem R2 (cópia completa local)
LOTE="${BACKUP_LOTE:-200}"                          # arquivos por lote no incremental
[[ "$LOTE" =~ ^[0-9]{1,5}$ ]] && [ "$LOTE" -gt 0 ] || die "BACKUP_LOTE inválido"

AGE_RECIPIENT="$(ler_env AGE_RECIPIENT)"
R2_BUCKET="$(ler_env R2_BUCKET)"; R2_BUCKET="${R2_BUCKET:-agro-mro-backups}"
FOTOS_ARMAZENAMENTO="$(ler_env FOTOS_ARMAZENAMENTO)"; FOTOS_ARMAZENAMENTO="${FOTOS_ARMAZENAMENTO:-disco}"
R2_FOTOS_BUCKET="$(ler_env R2_FOTOS_BUCKET)"; R2_FOTOS_BUCKET="${R2_FOTOS_BUCKET:-agro-mro-fotos}"
COM_R2=0
if command -v rclone >/dev/null && rclone listremotes 2>/dev/null | grep -qx "$R2_REMOTE:" \
   && [[ "$AGE_RECIPIENT" == age1* ]]; then
  COM_R2=1
fi
if [ "$FOTOS_ARMAZENAMENTO" = "r2" ]; then
  # Fotos fora da VPS sem cópia criptografada no backup não pode: para aqui, antes de tudo.
  [ "$COM_R2" = "1" ] || die "FOTOS_ARMAZENAMENTO=r2 exige o backup no R2 (infra/vps/configurar_r2.sh)"
  rclone listremotes | grep -qx "$R2_FOTOS_REMOTE:" \
    || die "FOTOS_ARMAZENAMENTO=r2 exige o remote '$R2_FOTOS_REMOTE' (infra/vps/configurar_r2.sh --fotos)"
fi

log "backup ($MOTIVO): início -> $DEST"

# 1) Banco
usar_pg_de_producao
"$APP/scripts/db_backup.sh" agro_mro "$DUMP" >/dev/null

ENVIO=""
limpar_envio() { [ -n "$ENVIO" ] && rm -rf -- "$ENVIO"; rm -f "$FOTOS.partial"; }
trap limpar_envio EXIT

# 2) Sem R2: arquivos num tar.gz completo, lidos como o UID da API (a pasta é 750, dono 10001).
if [ "$COM_R2" = "0" ]; then
  docker run --rm --network none --user 10001:10001 -v "$UPLOADS:/u:ro" "$IMAGEM_API" \
    tar -C /u -czf - . > "$FOTOS.partial"
  gzip -t "$FOTOS.partial" || die "o tar.gz dos arquivos não passou no teste do gzip"
  mv "$FOTOS.partial" "$FOTOS"
  log "backup: arquivos ok ($(stat -c %s "$FOTOS") bytes, $(contar_fotos_producao | tr -d ' ') arquivo(s) na origem)"
fi

# 3) Somas de conferência (acumula os backups do dia no mesmo SHA256SUMS)
NOMES=("$(basename "$DUMP")")
[ -f "$FOTOS" ] && NOMES+=("$(basename "$FOTOS")")
( cd "$DEST" && sha256sum "${NOMES[@]}" >> SHA256SUMS )
PADROES=(); for n in "${NOMES[@]}"; do PADROES+=(-e " $n"); done
( cd "$DEST" && grep -F "${PADROES[@]}" SHA256SUMS | sha256sum -c --quiet - ) \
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
R2_BYTES=""
r2_retencao() {
  local dias minimo=7 limite n d
  dias="$(ler_env R2_RETENCAO_DIAS)"; dias="${dias:-30}"
  if ! [[ "$dias" =~ ^[0-9]{1,3}$ ]] || [ "$dias" -lt 7 ]; then
    die "R2_RETENCAO_DIAS inválido (número, 7 ou mais)"
  fi
  limite="$(date -u -d "$dias days ago" +%F)"
  mapfile -t PASTAS_R2 < <(rclone lsf --dirs-only "$R2_REMOTE:$R2_BUCKET" | tr -d '/' \
    | grep -E '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' | sort || true)
  n="${#PASTAS_R2[@]}"
  for d in "${PASTAS_R2[@]}"; do
    [ "$n" -gt "$minimo" ] || break
    [[ "$d" < "$limite" ]] || break
    # delete (e não purge): o purge consulta o versionamento do bucket, que o token não lê.
    rclone delete "$R2_REMOTE:$R2_BUCKET/$d"
    n=$((n-1))
    log "backup: retenção do R2 apagou $d"
  done
  # Arquivos que sumiram da origem: guardados R2_RETENCAO_DIAS e depois apagados de vez.
  mapfile -t APAGADOS_R2 < <(rclone lsf --dirs-only "$R2_REMOTE:$R2_BUCKET/apagados" 2>/dev/null | tr -d '/' \
    | grep -E '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' | sort || true)
  for d in "${APAGADOS_R2[@]}"; do
    [[ "$d" < "$limite" ]] || break
    rclone delete "$R2_REMOTE:$R2_BUCKET/apagados/$d"
    log "backup: retenção do R2 apagou apagados/$d"
  done
}
r2_bytes_usados() {
  local b
  b="$(rclone size --json "$R2_REMOTE:$R2_BUCKET" | sed -n 's/.*"bytes":\([0-9]*\).*/\1/p')"
  [[ "$b" =~ ^[0-9]+$ ]] || die "não consegui ler o tamanho do bucket no R2"
  printf '%s' "$b"
}

# --- incremental -------------------------------------------------------------------------------
# Listas de chaves (uma por linha, ordenadas). Só nomes que o produto gera: letras, números,
# "/", ".", "_" e "-". Qualquer outro nome para o backup (não deveria existir).
CHAVE_OK='^[A-Za-z0-9][A-Za-z0-9/._-]*$'
conferir_lista() { # arquivo
  local ruim
  ruim="$(grep -cvE "$CHAVE_OK" "$1" || true)"
  [ "$ruim" = "0" ] || die "há $ruim nome(s) inesperado(s) na origem; confira a pasta (nada foi enviado)"
  if grep -qE '(^|/)\.\.(/|$)' "$1"; then die "nome com '..' na origem (nada foi enviado)"; fi
}
listar_disco() { # só arquivos prontos: sem o temporário do envio (.tmp) nem o teste de escrita
  docker run --rm --network none --user 10001:10001 -v "$UPLOADS:/u:ro" "$IMAGEM_API" \
    find /u -type f ! -name '*.tmp' ! -name '.escrita-*' -printf '%P\n'
}
baixar_lote_disco() { # lista, destino
  docker run --rm -i --network none --user 10001:10001 -v "$UPLOADS:/u:ro" "$IMAGEM_API" \
    tar -C /u -cf - -T - < "$1" | tar -C "$2" -xf -
}
# Lista recursiva; pasta que ainda não existe (código 3 do rclone) = lista vazia. Outro erro para.
lsf_ou_vazio() {
  local rc=0
  rclone lsf -R --files-only "$1" 2>"$ENVIO/lsf.err" || rc=$?
  if [ "$rc" != "0" ] && [ "$rc" != "3" ]; then
    cat "$ENVIO/lsf.err" >&2; die "não consegui listar ${1#*:} no R2 (rclone $rc)"
  fi
}
listar_fotos_r2() { lsf_ou_vazio "$R2_FOTOS_REMOTE:$R2_FOTOS_BUCKET"; }
baixar_lote_fotos_r2() { # lista, destino
  rclone copy --no-traverse --files-from-raw "$1" "$R2_FOTOS_REMOTE:$R2_FOTOS_BUCKET" "$2"
}

# espelhar PREFIXO LISTAR BAIXAR: envia o que falta e move para apagados/ o que sumiu.
espelhar() {
  local prefixo="$1" listar="$2" baixar="$3" n_novos n_sumiram k lote claro cifrado
  local origem="$ENVIO/$prefixo.origem" remoto="$ENVIO/$prefixo.remoto"
  "$listar" | LC_ALL=C sort -u > "$origem"
  conferir_lista "$origem"
  lsf_ou_vazio "$R2_REMOTE:$R2_BUCKET/$prefixo" | sed 's/\.age$//' | LC_ALL=C sort -u > "$remoto"
  LC_ALL=C comm -23 "$origem" "$remoto" > "$ENVIO/$prefixo.novos"
  LC_ALL=C comm -13 "$origem" "$remoto" > "$ENVIO/$prefixo.sumiram"
  n_novos="$(wc -l < "$ENVIO/$prefixo.novos" | tr -d ' ')"
  n_sumiram="$(wc -l < "$ENVIO/$prefixo.sumiram" | tr -d ' ')"

  # Em lotes: o disco temporário fica limitado (lote × tamanho do arquivo, em claro e cifrado).
  split -l "$LOTE" -d -a 6 "$ENVIO/$prefixo.novos" "$ENVIO/$prefixo.lote."
  for lote in "$ENVIO/$prefixo.lote."*; do
    [ -s "$lote" ] || continue
    claro="$ENVIO/claro"; cifrado="$ENVIO/cifrado"
    rm -rf -- "$claro" "$cifrado"; mkdir -p "$claro" "$cifrado"
    "$baixar" "$lote" "$claro"
    while IFS= read -r k; do
      [ -f "$claro/$k" ] || die "o arquivo $k não veio da origem"
      mkdir -p "$(dirname "$cifrado/$k")"
      age -r "$AGE_RECIPIENT" -o "$cifrado/$k.age" "$claro/$k"
    done < "$lote"
    rm -rf -- "$claro"
    rclone copy --no-traverse "$cifrado" "$R2_REMOTE:$R2_BUCKET/$prefixo"
    rclone check --one-way "$cifrado" "$R2_REMOTE:$R2_BUCKET/$prefixo" \
      || die "rclone check: $prefixo/ no R2 não confere com o enviado"
    rm -rf -- "$cifrado"
  done

  # Sumiu da origem: move (cópia no próprio R2) para apagados/DIA, que a retenção limpa depois.
  while IFS= read -r k; do
    [ -n "$k" ] || continue
    rclone moveto "$R2_REMOTE:$R2_BUCKET/$prefixo/$k.age" "$R2_REMOTE:$R2_BUCKET/apagados/$DIA/$prefixo/$k.age"
  done < "$ENVIO/$prefixo.sumiram"
  log "backup: $prefixo/ ok ($n_novos novo(s), $n_sumiram movido(s) para apagados/$DIA, $(wc -l < "$origem" | tr -d ' ') na origem)"
}

if [ "$COM_R2" = "1" ]; then
  ENVIO="$(mktemp -d "$DEST/.r2.XXXXXX")"
  age -r "$AGE_RECIPIENT" -o "$ENVIO/$(basename "$DUMP").age" "$DUMP"
  # As somas são do conteúdo em claro: servem para conferir depois de descriptografar.
  grep -F -e "$(basename "$DUMP")" "$DEST/SHA256SUMS" > "$ENVIO/SHA256SUMS_${STAMP}_${MOTIVO}"
  mkdir -p "$ENVIO/dia"; mv "$ENVIO/$(basename "$DUMP").age" "$ENVIO/SHA256SUMS_${STAMP}_${MOTIVO}" "$ENVIO/dia/"
  ALVO="$R2_REMOTE:$R2_BUCKET/$DIA"
  rclone copy --no-traverse "$ENVIO/dia" "$ALVO"
  rclone check --one-way "$ENVIO/dia" "$ALVO" || die "rclone check: o R2 não confere com o enviado"
  log "backup: R2 ok ($ALVO)"

  # Arquivos de UPLOAD_DIR (sempre) e fotos do bucket (só no modo r2). Depois do dump: tudo o que
  # o dump cita já existe na origem quando a lista é tirada.
  espelhar arquivos listar_disco baixar_lote_disco
  if [ "$FOTOS_ARMAZENAMENTO" = "r2" ]; then
    espelhar fotos listar_fotos_r2 baixar_lote_fotos_r2
  fi
  rm -rf -- "$ENVIO"; ENVIO=""

  r2_retencao
  # Uso do bucket depois do envio e da limpeza; acima de R2_ALERTA_GB (padrão 8) o backup
  # termina com erro (código 3) DEPOIS de gravar o ULTIMO_OK, para aparecer no journal.
  R2_BYTES="$(r2_bytes_usados)"
  log "backup: R2 em uso $(awk -v b="$R2_BYTES" 'BEGIN{printf "%.2f", b/1073741824}') GB (bucket do backup)"
else
  log "backup: R2 ainda não configurado (só cópia local)"
fi

date -u +%Y-%m-%dT%H:%M:%SZ > "$BACKUPS/ULTIMO_OK.novo"
echo "motivo=$MOTIVO pasta=$DIA${R2_BYTES:+ r2_bytes=$R2_BYTES}" >> "$BACKUPS/ULTIMO_OK.novo"
# Cópia só destas duas linhas para o painel da equipe (/admin, "Saúde"): o contêiner da API não
# enxerga $BACKUPS (700, tem os dumps); enxerga só $ESTADO, em leitura.
mkdir -p "$ESTADO"; chmod 755 "$ESTADO"
install -m 644 "$BACKUPS/ULTIMO_OK.novo" "$ESTADO/.backup.novo"
mv "$ESTADO/.backup.novo" "$ESTADO/backup"
mv "$BACKUPS/ULTIMO_OK.novo" "$BACKUPS/ULTIMO_OK"
log "backup ($MOTIVO): OK -> ${NOMES[*]}"

if [ -n "$R2_BYTES" ]; then
  ALERTA_GB="$(ler_env R2_ALERTA_GB)"; ALERTA_GB="${ALERTA_GB:-8}"
  [[ "$ALERTA_GB" =~ ^[0-9]{1,4}$ ]] || die "R2_ALERTA_GB inválido (número inteiro de GB)"
  if [ "$R2_BYTES" -gt $((ALERTA_GB * 1073741824)) ]; then
    log "ALERTA: o bucket do backup passou de $ALERTA_GB GB (o gratuito vai até 10 GB por conta)."
    log "ALERTA: veja docs/operacao/r2-backup.md (subir R2_ALERTA_GB se o plano pago já cobre)."
    exit 3
  fi
fi
