# Academia: como funciona e como colocar os vídeos no ar

Tela `/app/academia` (lista) e `/app/academia/<aula>` (player). Desde 23/12/2026. Enquanto não há vídeo, o assinante vê todas as aulas como "Em breve".

## Como funciona

| Parte | Onde fica |
|---|---|
| Lista de aulas (trilha, ordem, título, resumo, duração, vídeo) | `backend/app/data/academia.json`, no repositório. Mudou: commit + deploy. |
| Vídeos | Bunny Stream. O arquivo nunca passa pela VPS nem entra no backup. |
| Quem pode assistir | Backend (`app/services/academia.py`), a cada pedido. |
| Aulas concluídas | Tabela `lesson_completions` (migração 0018), por pessoa. Vai na cópia dos dados e some com a conta. |

Ao abrir uma aula, o backend confere sessão, plano e se há vídeo, e devolve o endereço do player assinado, válido por **2 horas**. A chave que assina fica só na API. O link copiado para de abrir depois desse prazo; isso não impede alguém de gravar a própria tela.

| Plano | O que abre |
|---|---|
| Intelligence ativo (inclui quem cancelou, até o fim do período pago) | todas as aulas com vídeo |
| Demonstração | nada: aviso "A Academia é só para assinantes" |
| Somente leitura (pagamento em aberto ou assinatura encerrada) | nada: aviso para regularizar ou assinar de novo |
| Bloqueado (estorno) | nada: o sistema leva para Seu plano |

Regra do Hugo (23/12/2026): só pagantes. O progresso fica guardado e volta quando a pessoa paga. O link de um vídeo já aberto vale até o fim das 2 horas. Para mudar a regra: `PLANOS_COM_ACADEMIA`, em `app/services/academia.py`.

## Ligar o Bunny Stream (uma vez)

1. Crie a conta em bunny.net (no nome da empresa) e uma biblioteca de vídeos em **Stream**.
2. Na aba **Security** da biblioteca: ligue a autenticação por token do player (embed view token) e, nos domínios permitidos, ponha `agromro.com.br`. **Sem ligar o token, qualquer pessoa com o endereço assiste.**
3. Anote o **número da biblioteca** e a **Token authentication key** (aba Security). Não é a "API key": o sistema não usa a API key.
4. Na VPS, no `/srv/agro-mro/app/.env` (como `deploy`):

   ```
   BUNNY_STREAM_BIBLIOTECA=123456
   BUNNY_STREAM_CHAVE_TOKEN=a-chave-da-aba-security
   ```

   As duas vão juntas; só uma preenchida e a API não sobe.
5. Recrie a API: `infra/vps/dc up -d api`.
6. O Nginx precisa da versão de `agro-seguranca.conf` com `frame-src https://player.mediadelivery.net` (sem ela o navegador bloqueia o player). Copiar os snippets: `docs/operacao/vps.md`.

## Publicar uma aula

1. Envie o MP4 (1080p, H.264) pelo painel do Bunny e espere terminar o processamento.
2. Copie o **Video ID** (formato `eb1c4f77-0cda-46be-b47d-1118ad7c2ffe`).
3. Em `backend/app/data/academia.json`, na aula: `"video_id": "<id>"` e `"duracao_s"` (segundos; 8 min = 480).
4. Commit, PR, deploy. Aula com `video_id` abre; sem ele, continua "Em breve".

Aula nova: copie um bloco, na posição em que ela deve aparecer. Trilha nova: outro item em `trilhas`. O `slug` vai no endereço e guarda o progresso das pessoas: **não mude depois de publicar**. Título, resumo e ordem podem mudar à vontade. O teste `test_academia_api.py` recusa id malformado, campo desconhecido e repetição.

## Ver a tela com vídeos sem o Bunny (no PC)

Em `frontend/`, `VITE_API_MODO=mock npm run dev` e abra:

- `/app/academia`: como está hoje, tudo "Em breve";
- `/app/academia?academia=publicada`: com três aulas publicadas (página de exemplo no lugar do vídeo);
- `/app/academia?academia=publicada&plano=somente_leitura` (ou `demonstracao`): a tela bloqueada.

## Se o vídeo não abrir

- **Área em branco, com erro de "frame-src" no console:** falta atualizar o Nginx (passo 6).
- **403 dentro do player:** chave errada no `.env`, `video_id` de outra biblioteca ou domínio não permitido.
- **Aula continua "Em breve":** falta o `video_id` no JSON, as variáveis no `.env` ou recriar a API.

Referências: [token do player](https://bunny.net/docs/stream/token-authentication) e [incorporação](https://bunny.net/docs/stream/embedding).
