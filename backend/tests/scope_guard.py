"""Guarda de escopo por workspace (usado por test_workspace_scope_guard.py).

Toda tabela de dado de cliente precisa de:
  1. coluna workspace_id NOT NULL;
  2. FK de workspace_id para workspaces.id;
  3. um índice cuja PRIMEIRA coluna é workspace_id.
Exceções só por allowlist explícita, com motivo.
"""

from __future__ import annotations

from sqlalchemy import MetaData, Table

# Tabelas que NÃO são dado de um workspace. Cada entrada precisa de motivo.
ALLOWLIST: dict[str, str] = {
    "workspaces": "é a própria tabela de tenants",
    "users": "identidade global: um usuário pode pertencer a vários workspaces (vínculo em workspace_members)",
    "user_sessions": "a sessão existe antes de escolher o workspace; workspace_id anulável de propósito",
    "login_attempts": "a tentativa de login acontece antes de saber o workspace",
    "email_outbox": "e-mail da pessoa (senha, Google), antes ou fora de qualquer workspace",
    "password_reset_tokens": "a senha é da pessoa (identidade global), não de um workspace",
    "password_reset_requests": "o pedido de nova senha acontece antes de saber o workspace",
    "google_login_requests": "a ida ao Google acontece antes de saber o workspace",
    "email_change_requests": "o e-mail é da pessoa (identidade global), não de um workspace",
    "account_deletions": "registro mínimo de conta já apagada (LGPD): a pessoa e os espaços não existem mais",
    "signup_requests": "o cadastro acontece antes de existir a pessoa e o workspace",
    "payment_webhook_events": "o evento do gateway chega sem sessão; o espaço é achado pela assinatura",
    "payment_records": "pagamento guardado 5 anos depois que a conta e o espaço foram apagados",
    "news": "novidade do Agro MRO publicada pela equipe para todas as pessoas, de qualquer espaço",
    "staff_access_tokens": "link de acesso ao painel: é da pessoa da equipe, não de um espaço",
    "staff_log": "o que a equipe fez no painel; o número da conta fica sem FK para o registro sobreviver ao apagamento",
    "closed_accounts": "só as datas de contas já apagadas, para os números do negócio; o espaço não existe mais",
    "access_records": "registro de acesso da pessoa (Marco Civil): sobrevive à conta e ao espaço apagados",
    "access_record_views": "inventário de quem consultou os registros de acesso; não é dado de espaço",
    "usage_days": "dia de uso da pessoa (tela Uso do painel); some com a conta",
    "screen_views_daily": "total de aberturas de cada tela por dia, sem dizer quem nem de qual espaço",
    "site_visits_daily": "total de visitas da landing por dia, sem login e sem espaço",
    "news_reads": "a novidade lida é da pessoa (identidade global); a novidade não é de espaço nenhum",
}


def problems_for(table: Table) -> list[str]:
    col = table.columns.get("workspace_id")
    if col is None:
        return [f"{table.name}: sem coluna workspace_id"]
    out: list[str] = []
    if col.nullable:
        out.append(f"{table.name}: workspace_id aceita NULL")
    if not any(fk.target_fullname == "workspaces.id" for fk in col.foreign_keys):
        out.append(f"{table.name}: workspace_id sem FK para workspaces.id")
    if not any(ix.columns and list(ix.columns)[0].name == "workspace_id" for ix in table.indexes):
        out.append(f"{table.name}: nenhum índice começa por workspace_id")
    return out


def check_workspace_scope(metadata: MetaData, allowlist: dict[str, str] | None = None) -> list[str]:
    allow = ALLOWLIST if allowlist is None else allowlist
    out: list[str] = []
    for name in sorted(metadata.tables):
        if name in allow:
            continue
        out.extend(problems_for(metadata.tables[name]))
    return out
