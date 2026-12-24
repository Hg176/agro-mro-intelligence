# Cobrança das assinaturas (Asaas)

Plano Intelligence pago pelo Asaas: R$ 100/mês, ciclo mensal, fatura hospedada no Asaas (o cliente
escolhe Pix, boleto ou cartão lá; dado de cartão nunca passa pelo Agro MRO). Tudo fica **desligado**
até a chave e o token estarem no `.env`: sem eles, a tela Seu plano mostra o assinar pelo e-mail do
comercial e o webhook responde 401.

## 1. Regras (decididas em 22/12/2026)

| Situação | O que acontece |
|---|---|
| Dono informa CPF **ou** CNPJ e clica em Assinar | cria cliente + assinatura no Asaas e abre a página da 1ª fatura |
| Pagamento confirmado (`PAYMENT_CONFIRMED` ou `PAYMENT_RECEIVED`) | plano fica `ativo` |
| Fatura vencida (`PAYMENT_OVERDUE`) | `somente_leitura` até não sobrar fatura vencida (duas vencidas: as duas precisam ser pagas) |
| Estorno ou contestação (`PAYMENT_REFUNDED`, `PAYMENT_CHARGEBACK_REQUESTED`, `PAYMENT_CHARGEBACK_DISPUTE`) | `bloqueado`: só Seu plano e Minha conta abrem; desbloqueio manual (§5) |
| Dono cancela | assinatura apagada no Asaas (nenhuma nova cobrança); plano segue ativo até o fim do mês pago, depois `somente_leitura` sem prazo; dados ficam até excluir a conta |
| Evento de uma assinatura antiga | ignorado (não rebaixa o plano atual) |
| Excluir a conta com assinatura aberta | recusado: cancele antes em Seu plano |
| Conta excluída ou espaço apagado | faturas pagas e estornadas viram `payment_records` (ids do Asaas, documento mascarado, valor e datas; sem nome nem e-mail), guardadas 5 anos (decisão de 12/12/2026) e apagadas depois pela tarefa diária (§6) |

Chamada ao Asaas que não responde **não é repetida sozinha** (gravação incerta). A próxima tentativa
do dono procura a assinatura no Asaas pela referência (`ws{espaço}-a{id}`) antes de criar outra:
nada é cobrado em dobro.

## 2. Variáveis do `.env`

```bash
ASAAS_AMBIENTE=producao            # ou sandbox (padrão)
ASAAS_API_KEY='$aact_prod_...'     # aspas SIMPLES: a chave começa com $ e o Compose trocaria o $aact
ASAAS_WEBHOOK_TOKEN=...            # 32 a 255 caracteres, sem espaços; gere com: openssl rand -hex 24
```

A API não sobe se só uma das duas estiver preenchida, se a chave não for do ambiente
(`$aact_hmlg_` = sandbox, `$aact_prod_` = produção) ou se o token for curto.

## 3. Ligar na VPS

1. No painel do Asaas: **Integrações → Chaves de API → Gerar chave**. Copie (ela só aparece uma vez).
2. Gere o token do webhook na VPS e guarde num lugar seguro (gerenciador de senhas):
   ```bash
   ssh agro-deploy
   cd /srv/agro-mro/app
   openssl rand -hex 24
   ```
3. Edite o `.env` (`nano .env`) e acrescente as três linhas da §2.
4. **Antes de reiniciar**, confira o `.env` num contêiner descartável (a API em uso não é tocada):
   ```bash
   infra/vps/dc run --rm -T --no-deps api python -c "from app.core.config import load_settings; s = load_settings(); print('Asaas ligado:', s.cobranca_ativa(), s.ASAAS_AMBIENTE)"
   ```
   Tem que sair `Asaas ligado: True producao` (ou `sandbox`). Se sair erro, corrija o `.env`: com a
   configuração recusada a API não sobe, e o `deploy.sh` não desfaz nada sozinho.
5. Recrie a API para ler o `.env`: `infra/vps/dc up -d --no-deps api`.
6. No painel do Asaas: menu do usuário, **Integrações**, **Webhooks**, **Criar Webhook**:
   - URL: `https://agromro.com.br/api/v1/pagamentos/asaas`
   - Versão da API: v3; tipo de envio: **sequencial**
   - Token de autenticação: o mesmo `ASAAS_WEBHOOK_TOKEN`
   - E-mail de aviso de falha: o do Hugo
   - Eventos: todos de **Cobranças** (`PAYMENT_*`) e de **Assinaturas** (`SUBSCRIPTION_*`)
   - Webhook ativo e fila ativa
7. Confira: a tela Seu plano (na demonstração) passa a mostrar o campo "CPF ou CNPJ para a nota
   fiscal". Logs: `infra/vps/dc logs --tail 50 api | grep cobranca` (só o tipo do evento e o
   resultado; nunca o corpo).

O webhook só responde 200 quando gravou o evento. Se o Asaas receber 15 falhas seguidas, a fila dele
pausa: depois de corrigir, reative a fila no painel (os eventos represados chegam em ordem).

## 4. Testar no sandbox primeiro

Use uma conta de sandbox (`https://sandbox.asaas.com`) com `ASAAS_AMBIENTE=sandbox` e chave
`$aact_hmlg_`. Para o webhook chegar, a API precisa estar num endereço público (a VPS). Roteiro:

1. Chave: no painel do sandbox, menu do usuário, **Integrações**, **Chaves de API**. A chave aparece
   uma vez só (até 10 por conta; desativada depois de 3 meses sem uso).
2. Espaço de teste em demonstração, com você como dono (N = id que o primeiro comando mostrar):
   ```bash
   infra/vps/dc run --rm -T api python -m app.cli criar-espaco --nome "Teste Asaas" --plano demonstracao
   infra/vps/dc run --rm -T api python -m app.cli adicionar-membro --email SEU_EMAIL --workspace-id N --papel dono
   ```
   Escolha esse espaço ao entrar e assine com o seu próprio CPF ou CNPJ (o sandbox pede para não
   usar dados de terceiros e pode mandar e-mail de verdade).
3. Na página da fatura do sandbox, pague com o cartão de teste (pela documentação do Asaas:
   4444 4444 4444 4444, CVV 123, validade futura) ou confirme o recebimento da cobrança no painel.
   O plano deve virar **ativo** sozinho.
4. Cancele em Seu plano: o plano segue ativo e aparece "Ativo até".
5. Enquanto estiver no sandbox, qualquer conta em demonstração vê o Assinar (nada é cobrado de
   verdade). Ao terminar, apague o espaço de teste (`apagar-espaco`, ver vps.md §4) e volte para
   produção trocando as três variáveis e o webhook (URL igual, token novo).

## 5. Desbloquear depois de um estorno

Depois de resolver com o cliente (o estorno foi indevido, ou ele pagou de outra forma), pelo painel da equipe, na conta
do cliente ([painel-admin.md](painel-admin.md)), ou por comando:

```bash
ssh agro-deploy
cd /srv/agro-mro/app
infra/vps/dc run --rm -T --no-deps api python -m app.cli desbloquear-conta --workspace-id N
```

O estado volta pelo que as faturas dizem (ativo, ou somente leitura se houver vencida).

## 6. Tarefa diária

O timer `agro-demos` (13:00 UTC) também passa para somente leitura as assinaturas canceladas cujo
período pago terminou e apaga os `payment_records` com mais de 5 anos. Não precisa de nada novo no
servidor.

## 7. O que não está feito

- Nota fiscal de serviço: o Asaas pode emitir, mas a configuração fiscal (código de serviço,
  alíquota, município) é do contador. O CPF/CNPJ da nota já vai para o cadastro do cliente no Asaas.
- Filtro de IP do webhook no Nginx (IPs oficiais do Asaas): não ligado; o token já recusa quem não
  é o Asaas. Dá para acrescentar se quiser uma barreira a mais.
