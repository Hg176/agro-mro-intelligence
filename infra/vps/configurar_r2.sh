#!/usr/bin/env bash
# Liga a cópia externa do backup no Cloudflare R2 (V-10). Rodar como deploy, NUM TERMINAL:
#
#   ssh -t agro-deploy /srv/agro-mro/app/infra/vps/configurar_r2.sh
#
# Pergunta (as chaves não aparecem no chat, no histórico do shell nem na lista de processos):
#   - ID da conta Cloudflare (32 caracteres, aparece na página do R2);
#   - Access Key ID e Secret Access Key do token do R2 (permissão só no bucket);
#   - nome do bucket (padrão agro-mro-backups);
#   - chave PÚBLICA do age (age1...). A chave privada fica só com o Hugo, nunca aqui.
#
# Grava o remote "r2" no rclone.conf do deploy (modo 600) e AGE_RECIPIENT/R2_BUCKET no .env.
# Depois testa: escreve, lê e apaga um arquivo de prova no bucket, e criptografa um texto com
# a chave pública. Rodar de novo substitui a configuração (pergunta antes).
#
# Fotos no R2 (docs/operacao/fotos-r2.md), DEPOIS do backup configurado:
#
#   ssh -t agro-deploy /srv/agro-mro/app/infra/vps/configurar_r2.sh --fotos
#
# Pergunta o bucket das fotos e DOIS tokens dele:
#   - token da API (Object Read & Write só nesse bucket) -> R2_FOTOS_CONTA, R2_FOTOS_BUCKET,
#     R2_FOTOS_CHAVE_ID e R2_FOTOS_CHAVE_SECRETA no .env (a API lê pelo docker-compose);
#   - token do backup (Object Read only no mesmo bucket) -> remote "r2fotos" no rclone.conf.
# Testa: a API grava, lê e apaga uma prova; o token do backup lista e NÃO consegue gravar.
# Não liga FOTOS_ARMAZENAMENTO=r2: isso é passo seguinte, depois de migrar as fotos.
set -euo pipefail
VPS="$(cd "$(dirname "$0")" && pwd)"
source "$VPS/comum.sh"

MODO="backup"
case "${1:-}" in
  "") ;;
  --fotos) MODO="fotos" ;;
  *) die "uso: configurar_r2.sh [--fotos]" ;;
esac

[ -t 0 ] || die "rode num terminal: ssh -t agro-deploy $0"
[ "$(id -un)" = "deploy" ] || die "rode como deploy (ssh -t agro-deploy)"
command -v rclone >/dev/null || die "rclone não instalado"
command -v age >/dev/null || die "age não instalado"
[ -f "$APP/.env" ] || die "não achei $APP/.env"

# Tira o lixo que alguns terminais põem ao colar ([200~ ... [201~) e espaços.
limpar() {
  local v="$1"
  v="${v//$'\e'\[200~/}"; v="${v//$'\e'\[201~/}"; v="${v//\[200~/}"; v="${v//\[201~/}"
  printf '%s' "$v" | tr -d '[:space:]~'
}
perguntar() { # texto, regex, [-s para esconder], [padrão]
  local texto="$1" regex="$2" esconder="${3:-}" padrao="${4:-}" v
  while true; do
    if [ "$esconder" = "-s" ]; then
      read -r -s -p "$texto: " v; echo >&2
    else
      read -r -p "$texto${padrao:+ [$padrao]}: " v
    fi
    v="$(limpar "$v")"; v="${v:-$padrao}"
    if [[ "$v" =~ $regex ]]; then printf '%s' "$v"; return 0; fi
    echo "  Não parece certo. Confira e cole de novo (Ctrl+C cancela)." >&2
  done
}

# .env: troca a linha se existir, senão acrescenta. O .env é 600 e só do deploy.
grava_env() {
  local nome="$1" valor="$2" tmp
  tmp="$(mktemp "$APP/.env.XXXXXX")"
  grep -v -E "^$nome=" "$APP/.env" > "$tmp" || true
  printf '%s=%s\n' "$nome" "$valor" >> "$tmp"
  chmod 600 "$tmp"; mv "$tmp" "$APP/.env"
}
# grava_remote NOME CONTA CHAVE_ID SEGREDO: acrescenta o remote no rclone.conf (600).
grava_remote() {
  local conf
  conf="$(rclone config file | tail -1)"
  mkdir -p "$(dirname "$conf")"; chmod 700 "$(dirname "$conf")"
  umask 077; touch "$conf"; chmod 600 "$conf"
  # no_check_bucket: o token só enxerga o bucket; sem isto o rclone tenta criar o bucket e
  # leva 403. acl=private: nada público.
  cat >> "$conf" <<EOF

[$1]
type = s3
provider = Cloudflare
access_key_id = $3
secret_access_key = $4
endpoint = https://$2.r2.cloudflarestorage.com
acl = private
no_check_bucket = true
EOF
  log "remote '$1' gravado em $conf"
}

if [ "$MODO" = "fotos" ]; then
  rclone listremotes | grep -qx "$R2_REMOTE:" || die "configure antes o backup no R2 (sem --fotos)"
  if rclone listremotes | grep -qx "$R2_FOTOS_REMOTE:"; then
    read -r -p "Já existe o remote '$R2_FOTOS_REMOTE'. Substituir? [s/N] " resp
    [[ "$resp" =~ ^[sS]$ ]] || die "nada mudou"
    rclone config delete "$R2_FOTOS_REMOTE"
  fi
  echo "Cole cada valor e aperte Enter. Os segredos não aparecem enquanto você cola."
  CONTA="$(perguntar "ID da conta Cloudflare (Account ID)" '^[0-9a-f]{32}$')"
  BUCKET="$(perguntar "Nome do bucket das fotos" '^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$' '' 'agro-mro-fotos')"
  echo "1) Token da API (Object Read & Write, só no bucket $BUCKET):"
  API_ID="$(perguntar "   Access Key ID" '^[A-Za-z0-9]{16,128}$')"
  API_SEGREDO="$(perguntar "   Secret Access Key (não aparece)" '^[A-Za-z0-9]{32,128}$' -s)"
  echo "2) Token do backup (Object Read only, no mesmo bucket):"
  BK_ID="$(perguntar "   Access Key ID" '^[A-Za-z0-9]{16,128}$')"
  BK_SEGREDO="$(perguntar "   Secret Access Key (não aparece)" '^[A-Za-z0-9]{32,128}$' -s)"
  [ "$API_ID" != "$BK_ID" ] || die "os dois tokens são o mesmo: o do backup precisa ser só de leitura"

  # Testes por remotes só em memória (variáveis de ambiente do rclone, que só o próprio deploy
  # enxerga), antes de gravar qualquer coisa.
  export RCLONE_CONFIG_APITESTE_TYPE=s3 RCLONE_CONFIG_APITESTE_PROVIDER=Cloudflare \
    RCLONE_CONFIG_APITESTE_ACCESS_KEY_ID="$API_ID" RCLONE_CONFIG_APITESTE_SECRET_ACCESS_KEY="$API_SEGREDO" \
    RCLONE_CONFIG_APITESTE_ENDPOINT="https://$CONTA.r2.cloudflarestorage.com" \
    RCLONE_CONFIG_APITESTE_NO_CHECK_BUCKET=true
  export RCLONE_CONFIG_BKTESTE_TYPE=s3 RCLONE_CONFIG_BKTESTE_PROVIDER=Cloudflare \
    RCLONE_CONFIG_BKTESTE_ACCESS_KEY_ID="$BK_ID" RCLONE_CONFIG_BKTESTE_SECRET_ACCESS_KEY="$BK_SEGREDO" \
    RCLONE_CONFIG_BKTESTE_ENDPOINT="https://$CONTA.r2.cloudflarestorage.com" \
    RCLONE_CONFIG_BKTESTE_NO_CHECK_BUCKET=true
  PROVA="_teste-conexao/$(date -u +%Y%m%dT%H%M%SZ).txt"
  LOCAL_PROVA="$(mktemp)"; VOLTA_PROVA="$(mktemp)"
  trap 'rm -f "$LOCAL_PROVA" "$VOLTA_PROVA"' EXIT
  echo "prova de escrita" > "$LOCAL_PROVA"
  rclone copyto "$LOCAL_PROVA" "apiteste:$BUCKET/$PROVA" \
    || die "o token da API não gravou no bucket (confira conta, chaves, bucket e a permissão Read & Write)"
  if ! rclone copyto "apiteste:$BUCKET/$PROVA" "$VOLTA_PROVA" || ! cmp -s "$LOCAL_PROVA" "$VOLTA_PROVA"; then
    die "o token da API gravou mas não leu de volta"
  fi
  # Token do backup: precisa listar e ler, e NÃO pode gravar.
  rclone lsf "bkteste:$BUCKET/_teste-conexao" >/dev/null || die "o token do backup não lista o bucket"
  rclone copyto "bkteste:$BUCKET/$PROVA" "$VOLTA_PROVA" || die "o token do backup não lê o bucket"
  if rclone copyto "$LOCAL_PROVA" "bkteste:$BUCKET/_teste-conexao/nao-devia.txt" 2>/dev/null; then
    rclone deletefile "apiteste:$BUCKET/_teste-conexao/nao-devia.txt" || true
    die "o token do backup CONSEGUIU gravar: crie outro só com Object Read only"
  fi
  rclone deletefile "apiteste:$BUCKET/$PROVA" || die "o token da API não apagou a prova (precisa de Read & Write)"

  grava_remote "$R2_FOTOS_REMOTE" "$CONTA" "$BK_ID" "$BK_SEGREDO"
  grava_env R2_FOTOS_CONTA "$CONTA"
  grava_env R2_FOTOS_BUCKET "$BUCKET"
  grava_env R2_FOTOS_CHAVE_ID "$API_ID"
  grava_env R2_FOTOS_CHAVE_SECRETA "$API_SEGREDO"
  unset API_SEGREDO BK_SEGREDO RCLONE_CONFIG_APITESTE_SECRET_ACCESS_KEY RCLONE_CONFIG_BKTESTE_SECRET_ACCESS_KEY
  log ".env: R2_FOTOS_CONTA, R2_FOTOS_BUCKET, R2_FOTOS_CHAVE_ID e R2_FOTOS_CHAVE_SECRETA gravados"
  echo
  echo "Bucket das fotos testado: a API grava, lê e apaga; o backup só lê."
  echo "Próximo passo: docs/operacao/fotos-r2.md, \"Migrar as fotos\"."
  exit 0
fi

if rclone listremotes | grep -qx "$R2_REMOTE:"; then
  read -r -p "Já existe o remote '$R2_REMOTE'. Substituir? [s/N] " resp
  [[ "$resp" =~ ^[sS]$ ]] || die "nada mudou"
  rclone config delete "$R2_REMOTE"
fi

echo "Cole cada valor e aperte Enter. O segredo não aparece enquanto você cola."
CONTA="$(perguntar "ID da conta Cloudflare (Account ID)" '^[0-9a-f]{32}$')"
CHAVE_ID="$(perguntar "Access Key ID" '^[A-Za-z0-9]{16,128}$')"
SEGREDO="$(perguntar "Secret Access Key (não aparece)" '^[A-Za-z0-9]{32,128}$' -s)"
BUCKET="$(perguntar "Nome do bucket" '^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$' '' 'agro-mro-backups')"
AGE_PUB="$(perguntar "Chave pública do age (age1...)" '^age1[0-9a-z]{58}$')"

# rclone.conf: o deploy é o único dono; o arquivo nasce/fica com 600.
grava_remote "$R2_REMOTE" "$CONTA" "$CHAVE_ID" "$SEGREDO"
unset SEGREDO

# Não são segredos.
grava_env AGE_RECIPIENT "$AGE_PUB"
grava_env R2_BUCKET "$BUCKET"
log ".env: AGE_RECIPIENT e R2_BUCKET gravados"

# Testes
printf 'teste agro-mro %s\n' "$(date -u +%FT%TZ)" | age -r "$AGE_PUB" >/dev/null \
  || die "a chave pública do age não funcionou"
# Mesmo caminho do backup (arquivo com tamanho conhecido). "rclone rcat" manda em fluxo e o R2
# responde 501 NotImplemented, então não serve de teste.
PROVA="_teste-conexao/$(date -u +%Y%m%dT%H%M%SZ).txt"
LOCAL_PROVA="$(mktemp)"; VOLTA_PROVA="$(mktemp)"
trap 'rm -f "$LOCAL_PROVA" "$VOLTA_PROVA"' EXIT
echo "prova de escrita" > "$LOCAL_PROVA"
rclone copyto "$LOCAL_PROVA" "$R2_REMOTE:$BUCKET/$PROVA" \
  || die "não consegui gravar no bucket (confira ID da conta, chaves, nome do bucket e a permissão do token)"
if ! rclone copyto "$R2_REMOTE:$BUCKET/$PROVA" "$VOLTA_PROVA" || ! cmp -s "$LOCAL_PROVA" "$VOLTA_PROVA"; then
  die "gravei mas não consegui ler de volta"
fi
rclone deletefile "$R2_REMOTE:$BUCKET/$PROVA" || die "não consegui apagar o arquivo de prova (o token precisa de leitura e escrita)"
rclone rmdirs "$R2_REMOTE:$BUCKET/_teste-conexao" 2>/dev/null || true

echo
echo "R2 configurado e testado (gravou, leu e apagou um arquivo de prova no bucket '$BUCKET')."
echo "Próximo passo, ainda como deploy:  infra/vps/backup_diario.sh --motivo teste-r2"
