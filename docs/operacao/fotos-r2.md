# Fotos e espaço por cliente (cota, limites, R2)

Decisão do Hugo (14/12/2026): **10 GB por espaço**, aviso em 80%, **5 MB por envio**, backup
incremental, teto no arquivo gravado, limite de envios, limpeza de órfãos agendada e fotos no
Cloudflare R2 com link assinado. Tudo entra desligado onde depende de configuração.

## O que vale já no deploy (sem configurar nada)

| Proteção | Onde | Padrão |
|---|---|---|
| Cota por espaço: fotos (arquivo + miniatura) + planilhas guardadas. No limite, envio de foto ou planilha responde **409 `cota_cheia`** com mensagem humana | `COTA_ESPACO_GB` no `.env` | 10 |
| Cota da demonstração (planilha confirmada na demo não conta: o original é apagado) | `COTA_DEMONSTRACAO_MB` | 500 |
| Aviso na galeria da ficha de 80% para cima (`GET /api/v1/armazenamento`) | backend `app/services/cota.py` | 80% |
| 5 MB por envio, 25 MP, 3 fotos por posição | inalterado | — |
| Arquivo gravado (WebP) até **800 KiB**: o backend reduz qualidade/tamanho até caber | `TETO_GRAVADO_BYTES` em `imagens_material.py` | 800 KiB |
| Envios de foto por usuário: 30/min e 300/h (429 com `Retry-After`) + Nginx 60/min por IP só em POST/PUT de fotos | `imagens_material.py` e `agro-mro.conf.template` | — |
| Backup **incremental**: cada arquivo vai uma vez para o R2 (`arquivos/<chave>.age`); arquivo apagado vai para `apagados/AAAA-MM-DD/` e some depois de `R2_RETENCAO_DIAS` | `infra/vps/backup_diario.sh` | — |
| Limpeza de órfãos (arquivo sem registro, com mais de 1 h) toda semana | `agro-fotos-orfas.timer` (dom 05:30 UTC) | — |

Ver o uso de cada espaço na VPS:

```bash
ssh agro-deploy "cd /srv/agro-mro/app && infra/vps/dc run --rm -T --no-deps api python -m app.cli uso-armazenamento"
```

## Deploy deste PR (uma vez)

1. Deploy normal (`deploy.sh`): entra a migração **0009** (coluna `thumb_size_bytes`; fotos antigas
   ficam com 0 na miniatura, diferença desprezível).
2. Nginx (snippet com a CSP nova e a rota de fotos limitada): seguir `vps.md` §4 ("Nginx mudou").
3. Timer da limpeza de órfãos, como `hugo`:

```bash
ssh -t agro-hugo
cd /srv/agro-mro/app
sudo cp infra/vps/systemd/agro-fotos-orfas.* /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now agro-fotos-orfas.timer
systemctl list-timers agro-fotos-orfas.timer
```

Para ver antes o que ele apagaria (não apaga nada):

```bash
ssh agro-deploy "cd /srv/agro-mro/app && infra/vps/dc run --rm -T --no-deps api python -m app.cli limpar-fotos-orfas"
```

4. O primeiro backup depois do deploy sobe todos os arquivos de uma vez (os próximos, só os
   novos). Rodar o teste de restauração do R2 (`r2-backup.md`, passo 7) depois desse backup.

## Levar as fotos para o R2 (quando quiser tirar da VPS)

Enquanto `FOTOS_ARMAZENAMENTO=disco` (padrão), as fotos ficam em `/srv/agro-mro/uploads`.
Com `r2`, a API grava no bucket e o navegador recebe um **link assinado** (vale 6 horas, renovado
a cada hora; sem login não há link). O bucket é privado.

### 1. Bucket e dois tokens (painel da Cloudflare → R2)

1. Criar o bucket `agro-mro-fotos`, classe **Standard**, sem acesso público, sem domínio.
2. Token **da API**: "Object Read & Write", só no bucket `agro-mro-fotos`.
3. Token **do backup**: "Object Read only", só no bucket `agro-mro-fotos`.
4. Guardar os IDs e segredos só até o passo 2 (o script pergunta sem mostrar na tela).

### 2. Configurar na VPS

```bash
ssh -t agro-deploy /srv/agro-mro/app/infra/vps/configurar_r2.sh --fotos
```

Grava `R2_FOTOS_*` no `.env` (token da API) e o remote `r2fotos` no rclone (token do backup).
Testa que a API grava, lê e apaga, e que o token do backup **não** consegue gravar.

### 3. Migrar, virar a chave, migrar de novo

```bash
ssh agro-deploy
cd /srv/agro-mro/app
infra/vps/dc run --rm -T --no-deps api python -m app.cli migrar-fotos-r2      # copia (pode repetir)
sed -i 's/^FOTOS_ARMAZENAMENTO=.*/FOTOS_ARMAZENAMENTO=r2/' .env                # ou acrescentar a linha
grep -q '^FOTOS_ARMAZENAMENTO=' .env || echo 'FOTOS_ARMAZENAMENTO=r2' >> .env
infra/vps/dc up -d api
infra/vps/dc run --rm -T --no-deps api python -m app.cli migrar-fotos-r2      # pega as do meio
```

Abrir uma ficha com foto no navegador e conferir que a foto aparece. Só então:

```bash
infra/vps/dc run --rm -T --no-deps api python -m app.cli migrar-fotos-r2 --apagar-do-disco
```

(Ele só apaga do disco o que confirmou no bucket, e só com `FOTOS_ARMAZENAMENTO=r2`.)

### 4. Backup e teste

O backup passa a ler as fotos do bucket (token só leitura) e guarda cópia criptografada em
`fotos/<chave>.age` no bucket dos backups. Rodar `backup_diario.sh --motivo teste-fotos` e o
teste de restauração do R2. Os dois buckets somam no limite gratuito de 10 GB: ajustar
`R2_ALERTA_GB` quando passar a pagar o R2.

### Voltar para o disco

`FOTOS_ARMAZENAMENTO=disco` + `infra/vps/dc up -d api` só funciona se as fotos ainda estiverem no
disco (antes do `--apagar-do-disco`). Depois disso, voltar exige baixar o bucket para
`/srv/agro-mro/uploads` (`rclone copy r2fotos:agro-mro-fotos /srv/agro-mro/uploads`, como o
usuário 10001) antes de trocar.

## Cuidados

- Fotos podem mostrar o almoxarifado do cliente: mesmo cuidado do banco (não sai do ambiente).
- Link assinado não tem retry automático de escrita: falha ao gravar no R2 responde 503 e o
  usuário envia de novo; nada fica pela metade (o registro só entra depois do arquivo gravado).
- Exclusão de demonstração apaga também o prefixo do espaço no bucket.
