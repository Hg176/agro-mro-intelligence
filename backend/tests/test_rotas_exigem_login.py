"""Guarda: toda rota sob /api/v1 exige login, menos a ALLOWLIST explícita.

As rotas vêm do esquema OpenAPI da aplicação (lista pública das rotas efetivas, com prefixo e
método; os routers incluídos não aparecem soltos em app.routes nesta versão do FastAPI). Por
isso rota fora do esquema (include_in_schema=False) é proibida no código: ela escaparia daqui.
Chama sem cookie (com o cabeçalho de CSRF, para a recusa vir do login e não do CSRF) e espera
401. Rota nova sem login quebra o CI.
"""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app

APP_DIR = Path(__file__).resolve().parents[1] / "app"
METODOS = ("get", "head", "post", "put", "patch", "delete")

# (método, caminho) que respondem sem sessão. Cada uma com motivo.
ALLOWLIST = {
    ("GET", "/api/v1/health"): "saúde do processo (sem dado)",
    ("GET", "/api/v1/health/db"): "saúde do banco (sem dado)",
    ("POST", "/api/v1/sessao"): "é o próprio login",
    ("DELETE", "/api/v1/sessao"): "sair sem sessão responde 204",
    ("GET", "/api/v1/saude"): "monitor externo (sem dado)",
    ("HEAD", "/api/v1/saude"): "monitor externo (sem dado)",
    ("GET", "/api/v1/monitoramento/config"): "o navegador precisa saber se manda erros ao Sentry (sem dado)",
    ("POST", "/api/v1/monitoramento/sentry"): "erros da tela Entrar também contam; repassa só ao projeto do SENTRY_DSN_FRONT",
    ("GET", "/api/v1/sessao/opcoes"): "a tela Entrar precisa saber o que mostrar (sem dado)",
    ("GET", "/api/v1/sessao/google/inicio"): "é o início do login com Google",
    ("GET", "/api/v1/sessao/google/retorno"): "é a volta do login com Google",
    ("POST", "/api/v1/senha/esqueci"): "quem esqueceu a senha está sem sessão (resposta neutra)",
    ("POST", "/api/v1/senha/conferir"): "o link do e-mail é aberto sem sessão",
    ("POST", "/api/v1/senha/redefinir"): "o link do e-mail é aberto sem sessão",
    ("POST", "/api/v1/cadastro"): "quem cria conta ainda não tem sessão",
    ("POST", "/api/v1/cadastro/conferir"): "o link de confirmação é aberto sem sessão",
    ("POST", "/api/v1/cadastro/confirmar"): "a confirmação cria a conta e abre a primeira sessão",
    ("POST", "/api/v1/pagamentos/asaas"): "webhook do Asaas: servidor a servidor, autenticado pelo token do cabeçalho",
    ("POST", "/api/v1/uso/visita"): "conta a visita da landing e de criar conta: só soma um número do dia, sem gravar quem",
    ("POST", "/api/v1/conta/email/confirmar"): "o link do e-mail novo pode ser aberto em outro aparelho, sem sessão",
}


def _rotas_da_api() -> list[tuple[str, str]]:
    caminhos = create_app().openapi()["paths"]
    return sorted((m.upper(), p) for p, ops in caminhos.items() if p.startswith("/api/v1")
                  for m in ops if m in METODOS)


def test_a_guarda_enxerga_as_rotas() -> None:
    rotas = set(_rotas_da_api())
    assert set(ALLOWLIST) <= rotas, "allowlist cita rota que não existe"
    for esperada in (("GET", "/api/v1/me"), ("POST", "/api/v1/materials/{material_id}/analysis"),
                     ("GET", "/api/v1/materials/{material_id}/sheet"), ("PUT", "/api/v1/sessao/espaco"),
                     ("DELETE", "/api/v1/sessao/todas"),
                     ("DELETE", "/api/v1/materials/{material_id}/images/{image_id}"),
                     ("GET", "/api/v1/importacao"), ("POST", "/api/v1/importacao/arquivos"),
                     ("GET", "/api/v1/importacao/arquivos/{arquivo_id}/colunas"),
                     ("POST", "/api/v1/importacao/arquivos/{arquivo_id}/previa"),
                     ("PUT", "/api/v1/importacao/arquivos/{arquivo_id}/correcoes"),
                     ("POST", "/api/v1/importacao/arquivos/{arquivo_id}/confirmar"),
                     ("GET", "/api/v1/importacao/cargas/{carga_id}"), ("GET", "/api/v1/importacao/modelo"),
                     ("GET", "/api/v1/visao-geral"), ("GET", "/api/v1/visao-geral/excel"),
                     ("GET", "/api/v1/materiais"), ("GET", "/api/v1/materiais/excel"), ("GET", "/api/v1/busca"),
                     ("GET", "/api/v1/regras")):
        assert esperada in rotas
    assert len(rotas) >= 15


def test_nenhuma_rota_fora_do_esquema() -> None:
    usos = [str(p.relative_to(APP_DIR)) for p in APP_DIR.rglob("*.py")
            if "include_in_schema=False" in p.read_text(encoding="utf-8")]
    assert usos == []


def test_toda_rota_fora_da_allowlist_responde_401_sem_cookie(client: TestClient) -> None:
    falhas = []
    conferidas = 0
    for metodo, caminho in _rotas_da_api():
        if (metodo, caminho) in ALLOWLIST:
            continue
        url = re.sub(r"\{[^}]+\}", "1", caminho)
        r = client.request(metodo, url, json={}, headers={"X-Requested-With": "agro-mro"})
        conferidas += 1
        if r.status_code != 401 or r.json()["detail"]["code"] != "sessao_expirada":
            falhas.append(f"{metodo} {caminho} → {r.status_code}")
    assert falhas == []
    assert conferidas >= 10
