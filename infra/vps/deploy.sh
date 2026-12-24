#!/usr/bin/env bash
# Deploy do Agro MRO na VPS (roda como deploy, a partir de qualquer pasta):
#
#   infra/vps/deploy.sh                 # ref = BRANCH_DEPLOY do .env (padrão main)
#   infra/vps/deploy.sh feat/deploy-vps # um branch, uma tag ou um commit
#
# Passos (para no PRIMEIRO erro, mostra o que falhou e NÃO tenta de novo nem desfaz sozinho):
#   1. git fetch + checkout --detach do ref; mostra o commit.
#   2. build da imagem da API.
#   3. build do front (container Node, VITE_API_MODO=real) em /srv/agro-mro/www.novo.
#      Vem antes da migração: se o front não compila, nada no banco mudou ainda.
#   4. backup ANTES de migrar (backup_diario.sh --motivo pre-deploy).
#   5. migrações (dc run --rm migrar).
#   6. sobe postgres + api + calculo (fila da Visão geral) com a imagem nova.
#   7. publica o front: www -> www.anterior, www.novo -> www.
#   8. teste de saúde em 127.0.0.1 (/api/v1/saude), até 10 tentativas de 3 s, só leitura.
# Sem rollback automático: se falhar depois da migração, siga docs/operacao/vps.md ("Deploy
# falhou").
set -euo pipefail

# Tudo dentro de main(): o bash lê a função inteira antes de executar, então o checkout do
# passo 1 (que pode trocar este próprio arquivo) não muda o script no meio da execução.
main() {
  local VPS; VPS="$(cd "$(dirname "$0")" && pwd)"
  # shellcheck source=comum.sh
  source "$VPS/comum.sh"
  [ "$(id -un)" = "deploy" ] || die "rode como o usuário deploy (ssh agro-deploy)"
  [ -f "$APP/.env" ] || die "$APP/.env não existe (infra/vps/gerar_env.sh)"

  local REF="${1:-$(ler_env BRANCH_DEPLOY)}"; REF="${REF:-main}"
  cd "$APP"

  # 1) Código
  log "1/8 git: buscando '$REF'"
  if ! git diff --quiet || ! git diff --cached --quiet; then
    die "há mudança local não commitada em $APP; resolva à mão"
  fi
  git fetch --prune --tags origin
  local ALVO="$REF"
  if git rev-parse --verify -q "refs/remotes/origin/$REF" >/dev/null; then ALVO="origin/$REF"; fi
  git checkout -q --detach "$ALVO"
  log "1/8 git: $(git log -1 --format='%h %s (%cI)')"
  # Versão no ar para o Sentry (o compose lê do ambiente; docs/operacao/monitoramento.md).
  SENTRY_RELEASE="$(git rev-parse --short=12 HEAD)"; export SENTRY_RELEASE

  # 2) Imagem da API
  log "2/8 build da API"
  "$DC" build api

  # 3) Front em pasta nova
  log "3/8 build do front ($IMAGEM_NODE)"
  rm -rf "$BASE/www.novo"; mkdir -p "$BASE/www.novo"
  docker run --rm --user "$(id -u):$(id -g)" \
    -e HOME=/tmp -e npm_config_cache=/tmp/.npm -e VITE_API_MODO=real \
    -v "$APP:/repo" -v "$BASE/www.novo:/out" -w /repo/frontend \
    "$IMAGEM_NODE" \
    sh -c 'npm ci --no-audit --no-fund && npm run build -- --outDir /out --emptyOutDir && node scripts/verificar-build.mjs /out'
  [ -f "$BASE/www.novo/index.html" ] || die "build do front sem index.html"
  chmod -R a+rX "$BASE/www.novo"

  # 4) Backup antes de migrar (o banco precisa estar no ar)
  log "4/8 backup pre-deploy"
  "$VPS/backup_diario.sh" --motivo pre-deploy

  # 5) Migrações
  log "5/8 migrações"
  "$DC" run --rm migrar

  # 6) Banco + API
  log "6/8 subindo postgres + api + cálculo"
  # O serviço de cálculo termina o cálculo em andamento antes de trocar (até 120 s).
  "$DC" up -d postgres api calculo
  # Worker de e-mail: só com EMAIL_ATIVO=true no .env (docs/operacao/email.md). Desligado, para
  # o container se ele existir (não fica um worker velho rodando com a imagem antiga).
  if [ "$(ler_env EMAIL_ATIVO)" = "true" ]; then
    log "6/8 subindo o worker de e-mail"
    "$DC" --profile email up -d email
  else
    "$DC" --profile email stop email >/dev/null 2>&1 || true
  fi

  # 7) Front: troca de pasta (o Nginx lê /srv/agro-mro/www a cada requisição)
  log "7/8 publicando o front"
  rm -rf "$BASE/www.anterior"
  if [ -d "$BASE/www" ]; then mv "$BASE/www" "$BASE/www.anterior"; fi
  mv "$BASE/www.novo" "$BASE/www"

  # 8) Saúde (só leitura). Sem nova tentativa de deploy, sem rollback.
  log "8/8 teste de saúde"
  local _tentativa codigo=""
  for _tentativa in $(seq 1 10); do
    codigo="$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 http://127.0.0.1:8000/api/v1/saude || true)"
    [ "$codigo" = "200" ] && break
    sleep 3
  done
  if [ "$codigo" != "200" ]; then
    log "saúde: FALHOU (último status: ${codigo:-sem resposta}). Últimas linhas da API:"
    "$DC" logs --tail 80 api || true
    die "deploy parou no teste de saúde. Nada foi desfeito. Veja docs/operacao/vps.md (Deploy falhou)."
  fi
  log "deploy OK: $(git log -1 --format='%h %s') — /api/v1/saude = 200"
}

main "$@"
exit 0
