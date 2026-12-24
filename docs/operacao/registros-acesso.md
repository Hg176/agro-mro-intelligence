# Registros de acesso (6 meses)

O Marco Civil da Internet (Lei 12.965/2014, art. 15) manda a empresa guardar, sob sigilo e por 6
meses, a data e a hora em que cada pessoa usou o sistema e o endereço IP de onde usou. O Decreto
8.771/2016 (art. 13) pede guardar o mínimo, apagar no fim do prazo, limitar quem acessa e anotar cada
consulta. Migração 0022, 24/12/2026.

## O que fica guardado

Tabela `access_records`: uma linha por sessão, IP e hora do relógio.

| Campo | O que é |
|---|---|
| `ip`, `port` | endereço de quem acessou e a porta de origem do primeiro uso da hora |
| `first_at`, `last_at` | primeiro e último uso naquela hora (UTC; o último anda a cada 5 minutos) |
| `user_ref`, `session_ref` | número da conta e da sessão, sem ligação com as outras tabelas |
| `email_hash` | sha256 do e-mail. É o que identifica a conta depois que ela é apagada |

- **Não guarda** página aberta, ação, aparelho, nome nem e-mail em claro.
- **Por que a porta:** no celular e em muitos provedores, várias pessoas saem com o mesmo IP. Sem a
  porta, não dá para saber qual delas era. O Nginx manda o par `IP:porta` no `X-Forwarded-For`; com o
  site do Nginx desatualizado, o IP continua sendo guardado e a porta fica vazia.
- **Só quem entrou na conta.** Visita ao site sem login não vira linha aqui. Entrada recusada também não:
  fica em `login_attempts` por 24 h, para o bloqueio de senha.
- **Conta apagada não apaga os registros**: eles seguem até completar 6 meses.
- Não existe registro de antes do deploy da migração 0022.

## Prazo

184 dias (6 meses têm de 181 a 184). O `limpar-demos` (timer `agro-demos`, 1 vez por dia) apaga o que
passou disso e diz quantos foram. Nos backups, os registros somem com a própria retenção do backup.

## Consultar

Só com **ordem judicial** (Marco Civil, art. 15, § 3º). Confirme com o advogado antes de entregar.
Não existe tela: a consulta é por comando, na VPS, e fica anotada em `access_record_views` (quem
consultou, motivo, período, quantas linhas, quando e por quanto tempo), mesmo quando não acha nada.

```bash
cd /srv/agro-mro/app
infra/vps/dc run --rm -T --no-deps api python -m app.cli consultar-acessos \
  --email pessoa@exemplo.test --responsavel "Nome de quem consulta" --motivo "Processo nº ..." \
  --de 2026-12-01 --ate 2026-12-31
```

Sai um CSV na tela, com horas em UTC. `email_confere = nao` é um registro da mesma conta com outro
e-mail (a pessoa trocou). Se aparecer mais de uma `conta`, o e-mail já foi de contas diferentes: veja
qual é a do pedido antes de entregar.

Consultar direto no banco não fica anotado: use sempre o comando.

A própria pessoa recebe os registros dela em Minha conta, na cópia dos dados (`acessos.csv`).
