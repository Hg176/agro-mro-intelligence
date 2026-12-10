# Cadastro aberto com demonstração

Decisões de 10/12/2026: o Hugo aprovou o cadastro aberto ("caminho B"); a regra da demonstração
é do Sander; o prazo de guarda foi aprovado pelo Hugo e pelo Sander.

## O que a pessoa ganha

- Conta própria e um espaço **"Demonstração de &lt;primeiro nome&gt;"**, como dono, plano
  `demonstracao`.
- **Sem prazo de uso.** Até **10 linhas no MD (item + local)**. Movimentos livres, mas só ficam
  os das posições do MD; as outras linhas são ignoradas e o recibo diz quantas.
- O arquivo original enviado na demo é apagado assim que a carga é gravada (o recibo e os dados
  ficam). Nos planos pagos o arquivo continua guardado.
- Demonstração **sem acesso há 180 dias** é apagada com tudo (dados, cargas, arquivos, fotos).
  Avisos por e-mail aos donos **15 dias e 1 dia antes**; entrar uma vez zera o prazo. Quem não
  tem outro espaço tem a conta apagada junto e recebe o e-mail "sua demonstração foi apagada".
  Plano `ativo` ou `somente_leitura` nunca é tocado.

## Como a pessoa se cadastra

1. **E-mail e senha** em `/criar-conta`: nome, e-mail, senha (8 a 128) e o aceite dos termos e
   da privacidade. A resposta é sempre a mesma (não revela quem já tem conta). Sem conta: chega o
   link `/confirmar-cadastro#token=...` (24 h, uso único); a conta só é criada no clique em
   "Começar minha demonstração". Com conta: chega o aviso "você já tem conta".
2. **Google**, também em `/criar-conta`, depois do aceite: o e-mail já vem verificado pelo Google,
   então não há link de confirmação.

Limites por hora: 5 cadastros por IP (429) e 3 por e-mail (os seguintes são ignorados em
silêncio). O Nginx também limita `/api/v1/cadastro` como o login.

O aceite fica em `users.terms_version` e `users.terms_accepted_at`.

## Ligar (VPS)

Pré-requisitos: e-mail no ar (`EMAIL_ATIVO=true`, worker rodando; veja `email.md`), e o **texto
dos termos de uso e da política de privacidade aprovado pelo advogado**, publicado nas páginas
`/termos` e `/privacidade` (hoje mostram "em revisão jurídica").

No `.env` do servidor:

```
CADASTRO_ABERTO=true
TERMOS_VERSAO=2027-01
```

`TERMOS_VERSAO` é a versão publicada. Mudou o texto? Troque a versão: quem estava com a página
aberta precisa aceitar de novo. Sem `TERMOS_VERSAO` a API nem sobe com `CADASTRO_ABERTO=true`.
Depois: `infra/vps/deploy.sh` (aplica a migração 0007).

### Limpeza diária das demonstrações

Uma vez só, como root:

```
cp /srv/agro-mro/app/infra/vps/systemd/agro-demos.* /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now agro-demos.timer
systemctl list-timers 'agro-demos*'
```

Roda às 13:00 UTC (09:00 em Cuiabá). Para rodar na mão e ver o resultado:

```
infra/vps/dc run --rm -T --no-deps api python -m app.cli limpar-demos
journalctl -u agro-demos -n 50
```

O espaço só é apagado depois dos dois avisos e de pelo menos 20 h desde o último, mesmo que já
tenha passado de 180 dias (ex.: logo depois de ligar a limpeza).

## Fechar de novo

`CADASTRO_ABERTO=false` e deploy. O link "Criar conta grátis" some da tela Entrar e as rotas
respondem 404. Quem já tem conta continua entrando normalmente.
