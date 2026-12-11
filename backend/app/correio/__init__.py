"""Fila de e-mail (outbox no Postgres + worker). Veja docs/operacao/email.md.

- ``fila``: enfileirar (API, na mesma transação do evento), pegar lote, marcar resultado, limpar.
- ``modelos``: os textos dos e-mails (assunto, texto puro e HTML).
- ``envio``: quem entrega (SMTP do provedor ou console no dev).
- ``worker``: o processo (``python -m app.correio.worker``).
"""
