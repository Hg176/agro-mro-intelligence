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
set -euo pipefail
VPS="$(cd "$(dirname "$0")" && pwd)"
source "$VPS/comum.sh"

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
CONF="$(rclone config file | tail -1)"
mkdir -p "$(dirname "$CONF")"; chmod 700 "$(dirname "$CONF")"
umask 077; touch "$CONF"; chmod 600 "$CONF"
# no_check_bucket: o token só enxerga o bucket; sem isto o rclone tenta criar o bucket e
# leva 403. acl=private: nada público.
cat >> "$CONF" <<EOF

[$R2_REMOTE]
type = s3
provider = Cloudflare
access_key_id = $CHAVE_ID
secret_access_key = $SEGREDO
endpoint = https://$CONTA.r2.cloudflarestorage.com
acl = private
no_check_bucket = true
EOF
unset SEGREDO
log "remote '$R2_REMOTE' gravado em $CONF"

# .env: troca a linha se existir, senão acrescenta. Não são segredos.
grava_env() {
  local nome="$1" valor="$2" tmp
  tmp="$(mktemp "$APP/.env.XXXXXX")"
  grep -v -E "^$nome=" "$APP/.env" > "$tmp" || true
  printf '%s=%s\n' "$nome" "$valor" >> "$tmp"
  chmod 600 "$tmp"; mv "$tmp" "$APP/.env"
}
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
