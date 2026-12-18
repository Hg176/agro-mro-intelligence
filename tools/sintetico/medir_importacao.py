"""Mede, no PostgreSQL de desenvolvimento, a importação e a Visão geral com massa SINTÉTICA.

Sem HTTP de verdade: a aplicação roda no TestClient (mesmo código das rotas). Cada execução cria um
espaço novo ("Medição sintética ..."), um usuário e uma sessão, e no fim APAGA tudo o que criou
(linhas e arquivos em UPLOAD_DIR). Nada de dado de cliente.

    cd backend
    ../.venv/Scripts/dotenv.exe -f ../.env run -- ../.venv/Scripts/python.exe ../tools/sintetico/medir_importacao.py
    (opções: --posicoes 3344 --movimentos 50000 --dias 365 --execucoes 3 --manter)

Mede: confirmar o MD; confirmar os movimentos (só a resposta: o pré-cálculo da Visão geral, que
roda em segundo plano depois da resposta, é desligado aqui e medido à parte como "pre_calculo");
a Visão geral lida do cache.
Envio e prévia são medidos à parte (não entram nos limites). Ao fim, uma execução detalhada da
Visão geral separa leitura do banco, classificação, motor por posição, montagem e serialização.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import secrets
import shutil
import sys
import time
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RAIZ / "backend"), str(RAIZ)]

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core import senhas  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Material, MaterialMasterData, Movement, PlanningParameter, User, Workspace, WorkspaceMember  # noqa: E402
from app.api import importacao as rota_importacao  # noqa: E402
from app.services import visao_geral  # noqa: E402
from app.services.analise_material import populacao_de  # noqa: E402
from app.services.autenticacao import agora_utc, criar_sessao  # noqa: E402
from tools.sintetico.gerar_planilhas import gerar  # noqa: E402

API = "/api/v1/importacao"
TABELAS = ("calculo_fila", "visao_geral_leituras", "posicao_classes", "movements", "import_file_corrections", "planning_parameters",
           "material_master_data", "material_images", "materials", "import_loads", "import_column_mappings",
           "import_files", "workspace_members")


def _csv(linhas: list[list[str]]) -> bytes:
    saida = io.StringIO()
    csv.writer(saida, delimiter=";").writerows(linhas)
    return saida.getvalue().encode("utf-8")


def _preparar_espaco(app) -> tuple[int, int, str]:
    with Session(app.state.engine) as db:
        ws = Workspace(name=f"Medição sintética {secrets.token_hex(3)}", plan_state="ativo")
        user = User(email=f"medicao-{secrets.token_hex(4)}@exemplo.test", name="Medição Sintética",
                    password_hash=senhas.gerar_hash(secrets.token_urlsafe(18)), is_active=True)
        db.add_all([ws, user])
        db.flush()
        db.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="dono"))
        token, _ = criar_sessao(db, user.id, persistente=False, workspace_id=ws.id, agora=agora_utc())
        db.commit()
        return ws.id, user.id, token


def _limpar(app, ws: int, user_id: int) -> None:
    with Session(app.state.engine) as db:
        for tabela in TABELAS:
            db.execute(text(f"DELETE FROM {tabela} WHERE workspace_id = :w"), {"w": ws})
        db.execute(text("DELETE FROM user_sessions WHERE user_id = :u"), {"u": user_id})
        db.execute(text("DELETE FROM users WHERE id = :u"), {"u": user_id})
        db.execute(text("DELETE FROM workspaces WHERE id = :w"), {"w": ws})
        db.commit()
    shutil.rmtree(Path(app.state.settings.UPLOAD_DIR) / "importacoes" / str(ws), ignore_errors=True)


def _carga(cli: TestClient, conteudo: bytes, nome: str, dataset: str) -> dict[str, float]:
    t = {}
    t0 = time.perf_counter()
    r = cli.post(f"{API}/arquivos", files={"arquivo": (nome, conteudo, "text/csv")},
                 data={"dataset": dataset, "erp": "outro"})
    assert r.status_code == 201, r.text
    aid = r.json()["arquivo_id"]
    t["envio"] = time.perf_counter() - t0
    mapa = {c["campo"]: c["coluna"] for c in cli.get(f"{API}/arquivos/{aid}/colunas").json()["campos"]}
    t0 = time.perf_counter()
    r = cli.post(f"{API}/arquivos/{aid}/previa", json={"mapeamento": mapa, "lembrar": False})
    assert r.status_code == 200 and r.json()["com_erro"] == 0, r.text[:500]
    t["previa"] = time.perf_counter() - t0
    t0 = time.perf_counter()
    r = cli.post(f"{API}/arquivos/{aid}/confirmar", json={"modo": "append"})
    t["confirmar"] = time.perf_counter() - t0
    assert r.status_code == 202, r.text[:500]
    return t


def uma_execucao(app, md: bytes, mov: bytes) -> dict[str, float]:
    ws, user_id, token = _preparar_espaco(app)
    try:
        with TestClient(app) as cli:
            cli.cookies.set("agro_sessao", token, path="/api")
            cli.headers.update({"X-Requested-With": "agro-mro"})
            r_md = _carga(cli, md, "md.csv", "master_data")
            r_mov = _carga(cli, mov, "mov.csv", "movements")
            t0 = time.perf_counter()
            visao_geral.obter(app.state.sessionmaker, ws)  # o que a tarefa em segundo plano faz
            vg1 = time.perf_counter() - t0
            t0 = time.perf_counter()
            assert cli.get("/api/v1/visao-geral").status_code == 200
            vg2 = time.perf_counter() - t0
        detalhe = detalhar(app, ws)
        return {"md_envio": r_md["envio"], "md_previa": r_md["previa"], "md_confirmar": r_md["confirmar"],
                "mov_envio": r_mov["envio"], "mov_previa": r_mov["previa"], "mov_confirmar": r_mov["confirmar"],
                "pre_calculo": vg1, "vg_com_cache": vg2, **detalhe}
    finally:
        _limpar(app, ws, user_id)


def detalhar(app, ws: int) -> dict[str, float]:
    """Visão geral por partes, sem cache: onde está o tempo."""
    from app.services.leitura_posicoes import ler_posicoes

    with Session(app.state.engine) as db:
        t0 = time.perf_counter()
        materials = db.scalars(select(Material).where(Material.workspace_id == ws).order_by(Material.id)).all()
        masters = {r.material_id: r for r in db.scalars(select(MaterialMasterData).where(MaterialMasterData.workspace_id == ws))}
        grouped: dict[int, list] = defaultdict(list)
        for m in db.scalars(select(Movement).where(Movement.workspace_id == ws).order_by(Movement.id)):
            grouped[m.material_id].append(m)
        params = {r.material_id: r for r in db.scalars(select(PlanningParameter).where(PlanningParameter.workspace_id == ws))}
        t_banco = time.perf_counter() - t0
        t0 = time.perf_counter()
        pop = populacao_de(materials, masters, grouped, params)
        t_classes = time.perf_counter() - t0
        t0 = time.perf_counter()
        leituras = ler_posicoes(pop)
        t_motor = time.perf_counter() - t0
        t0 = time.perf_counter()
        visao = visao_geral.montar(leituras, agora_utc())
        linhas = [visao_geral.linha_excel(lp) for lp in leituras]
        t_montar = time.perf_counter() - t0
        t0 = time.perf_counter()
        json.dumps({"visao": visao, "linhas": linhas})
        t_json = time.perf_counter() - t0
        db.rollback()
    return {"vg_banco": t_banco, "vg_classes": t_classes, "vg_motor": t_motor, "vg_montar": t_montar,
            "vg_json": t_json}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--posicoes", type=int, default=3344)
    p.add_argument("--movimentos", type=int, default=50000)
    p.add_argument("--dias", type=int, default=365)
    p.add_argument("--execucoes", type=int, default=3)
    a = p.parse_args()
    if os.environ.get("APP_ENV") == "prod":
        sys.exit("Não rode a medição em produção.")
    md, mov = gerar(a.posicoes, a.dias, a.movimentos, com_erros=False)
    md_b, mov_b = _csv(md), _csv(mov)
    print(f"massa: {a.posicoes} posições, {len(mov) - 1} movimentos, {a.dias} dias "
          f"(MD {len(md_b) // 1024} KiB, movimentos {len(mov_b) // 1024} KiB)")
    app = create_app()
    # No TestClient a tarefa em segundo plano roda antes de a chamada voltar: desligada aqui para a
    # confirmação medir só a resposta; o pré-cálculo é medido à parte.
    rota_importacao.agendar_recalculo = lambda *_a, **_k: None
    resultados = []
    with TestClient(app):  # sobe o lifespan (engine) para preparar e limpar
        for i in range(a.execucoes):
            r = uma_execucao(app, md_b, mov_b)
            resultados.append(r)
            print(f"execução {i + 1}: " + ", ".join(f"{k} {v:.2f}s" for k, v in r.items()))
    print("\nfaixa (mínimo a máximo, s):")
    for chave in resultados[0]:
        valores = [r[chave] for r in resultados]
        print(f"  {chave:14s} {min(valores):7.2f} a {max(valores):7.2f}")


if __name__ == "__main__":
    main()
