"""Saúde dos dados (app.services.saude_dados + /api/v1/saude-dados) no PostgreSQL.

Massa sintética, uma posição por causa, em três períodos (coortes da ABC):

- Período A (01 a 10/01/2026): 000001 e 000002 completas nos dados + 000003 sem preço. Desde
  22/12/2026 (decisão do Sander, app/services/regras_produto.py) o preço ausente entra na ABC como
  R$ 0,01 e não trava mais as outras (antes: abc_cohort_incomplete nas três).
- Período B (01 a 20/01/2026): 000010 completa; 000011 sem unidade; 000012 unidade L sem
  múltiplo; 000013 sem LT; 000014 LT 30 (período de 20 dias); 000015 só entrada (PQR S, NS zero
  pela matriz V3); 000016 sem saldo final.
- Período C (01 a 15/01/2026): 000020 sem movimento (ABC D desde 22/12/2026) + 000021 completa (a
  ABC dela não fica mais travada pela 000020).
- 000030 sem data inicial: assume a do movimento mais antigo do espaço (01/01/2026, 22/12/2026).
- 000031 sem data final (período inválido); 000040 só nos movimentos (sem Dados Mestres).
- σLT e R vazios em todas: 5% do LT e 30 dias (padrão desde 22/12/2026).

Todas com 1 entrada no dia 1 e saídas de 1, 2 e 3 alternadas (salvo indicação). LT 2.
"""

from __future__ import annotations

import io
from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.models import Material, MaterialMasterData, Movement, PlanningParameter
from app.services.saude_dados import INFORMATIVAS
from tests.sessao_teste import cabecalhos, criar_espaco

URL = "/api/v1/saude-dados"
A = (date(2026, 1, 1), date(2026, 1, 10))
B = (date(2026, 1, 1), date(2026, 1, 20))
C = (date(2026, 1, 1), date(2026, 1, 15))

# code, período, unidade, LT, preço, saldo final, movimentos ("normal", "nenhum", "so_entrada")
POSICOES = [
    ("000001", A, "UN", 2, "3", "5", "normal"),
    ("000002", A, "PC", 2, "4", "5", "normal"),
    ("000003", A, "UN", 2, None, "5", "normal"),
    ("000010", B, "UN", 2, "3", "5", "normal"),
    ("000011", B, None, 2, "3", "5", "normal"),
    ("000012", B, "L", 2, "3", "5", "normal"),
    ("000013", B, "UN", None, "3", "5", "normal"),
    ("000014", B, "UN", 30, "3", "5", "normal"),
    ("000015", B, "UN", 2, "3", "5", "so_entrada"),
    ("000016", B, "UN", 2, "3", None, "normal"),
    ("000020", C, "UN", 2, "3", "5", "nenhum"),
    ("000021", C, "UN", 2, "3", "5", "normal"),
    ("000030", (None, A[1]), "UN", 2, "3", "5", "normal"),
    ("000031", (A[0], None), "UN", 2, "3", "5", "normal"),
]


def _mov(db: Session, ws: int, mid: int, dia: date, direcao: str, qtd: int) -> None:
    db.add(Movement(workspace_id=ws, material_id=mid, occurred_on=dia, direction=direcao, quantity=Decimal(qtd),
                    source="importacao", external_system="standard"))


def semear(engine: Engine, nome: str = "Saúde") -> tuple[int, dict[str, int]]:
    ids: dict[str, int] = {}
    with Session(engine) as db:
        ws = criar_espaco(db, nome)
        for code, (inicio, fim), un, lt, preco, saldo, movs in POSICOES:
            m = Material(workspace_id=ws, code=code, location="1001", short_description=f"Peça genérica {code}",
                         unit=un, unit_source="customer" if un else None)
            db.add(m)
            db.flush()
            ids[code] = m.id
            db.add(MaterialMasterData(
                workspace_id=ws, material_id=m.id, initial_stock_date=inicio, final_stock_date=fim,
                final_stock=None if saldo is None else Decimal(saldo),
                average_price=None if preco is None else Decimal(preco), xyz_criticality="X",
                xyz_source="agro_mro_default", purchasability=2, purchasability_source="customer",
                lead_time_days=lt))
            db.add(PlanningParameter(workspace_id=ws, material_id=m.id, lead_time_days=lt,
                                     service_level_source="default"))
            if movs == "nenhum":
                continue
            _mov(db, ws, m.id, A[0], "IN", 40)
            if movs == "normal":
                for d in range(((fim or A[1]) - A[0]).days + 1):
                    _mov(db, ws, m.id, A[0] + timedelta(days=d), "OUT", 1 + d % 3)
        so_mov = Material(workspace_id=ws, code="000040", location="1001")
        db.add(so_mov)
        db.flush()
        ids["000040"] = so_mov.id
        _mov(db, ws, so_mov.id, A[0], "OUT", 1)
        db.commit()
    return ws, ids


def pronta(client: TestClient, ws: int, papel: str = "dono"):
    r = client.get(URL, headers=cabecalhos(ws, papel))
    if r.status_code == 202:
        assert r.json()["estado"] == "calculando"
        r = client.get(URL, headers=cabecalhos(ws, papel))
    return r


def _por_causa(dados: dict) -> dict[str, dict]:
    return {p["causa"]: p for p in dados["pendencias"]}


def test_pendencias_por_causa_conferidas_a_mao(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    r = pronta(client, ws)
    assert r.status_code == 200, r.text
    d = r.json()
    assert set(d) == {"posicoes", "completas", "percentual_completas", "travadas_abc", "calculado_em",
                       "pendencias"}
    assert d["posicoes"] == 15
    # Saldo, PP e EM calculados (σLT e R pelo padrão): 000001, 000002, 000003 (preço só falta no
    # valor), 000010, 000021 e 000030 (data inicial assumida).
    assert d["completas"] == 6 and d["percentual_completas"] == str(Decimal(600) / Decimal(15))
    # Nenhuma ABC travada (sem preço = R$ 0,01; sem movimento = D; Sander, 22/12/2026).
    assert d["travadas_abc"] == 0
    p = _por_causa(d)
    assert [x["causa"] for x in d["pendencias"]] == [
        "sem_dados_mestres", "periodo_invalido", "sem_preco", "sem_movimento", "sem_saldo_final", "sem_unidade",
        "sem_lead_time", "historico_curto", "nivel_servico_zero", "data_inicial_assumida"]
    contagem = {c: (x["posicoes"], [e["code"] for e in x["exemplos"]]) for c, x in p.items()}
    assert contagem == {
        "sem_dados_mestres": (1, ["000040"]),
        "periodo_invalido": (1, ["000031"]),
        "sem_preco": (1, ["000003"]),
        "sem_movimento": (1, ["000020"]),
        "sem_saldo_final": (1, ["000016"]),
        "sem_unidade": (2, ["000011", "000012"]),
        "sem_lead_time": (1, ["000013"]),
        "historico_curto": (1, ["000014"]),
        "nivel_servico_zero": (2, ["000015", "000020"]),  # 000020: D/S pela matriz V3
        "data_inicial_assumida": (1, ["000030"]),
    }
    assert all(x["travam_abc"] is None for x in p.values())
    assert p["nivel_servico_zero"]["tipo"] == "informativa" and not p["nivel_servico_zero"]["planilha"]
    assert p["data_inicial_assumida"]["tipo"] == "informativa" and p["data_inicial_assumida"]["planilha"]
    assert all(x["tipo"] == "corrigir" and x["planilha"] for c, x in p.items() if c not in INFORMATIVAS)
    assert all("material_ids" not in x for x in d["pendencias"])  # só a planilha usa


def test_espaco_vazio_sem_pendencias(client: TestClient, app_engine: Engine) -> None:
    with Session(app_engine) as db:
        ws = criar_espaco(db, "Vazio")
        db.commit()
    d = pronta(client, ws).json()
    assert (d["posicoes"], d["completas"], d["travadas_abc"], d["pendencias"]) == (0, 0, 0, [])
    assert d["percentual_completas"] is None


def _planilha(client: TestClient, ws: int, causa: str, papel: str = "dono"):
    r = client.get(f"{URL}/planilha/{causa}", headers=cabecalhos(ws, papel))
    if r.status_code == 409:
        r = client.get(f"{URL}/planilha/{causa}", headers=cabecalhos(ws, papel))
    return r


def test_planilha_traz_a_linha_inteira_e_marca_o_que_falta(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    r = _planilha(client, ws, "sem_preco")
    assert r.status_code == 200, r.text
    assert r.headers["content-disposition"].startswith('attachment; filename="corrigir-sem-preco-')
    livro = load_workbook(io.BytesIO(r.content))
    assert livro.sheetnames == ["Dados Mestres", "Como usar"]
    aba = livro["Dados Mestres"]
    cab = [c.value for c in aba[1]]
    assert cab[:4] == ["Código", "Local", "Descrição", "Unidade"] and cab[-1] == "O que falta"
    linhas = list(aba.iter_rows(min_row=2, values_only=True))
    assert len(linhas) == 1
    linha = dict(zip(cab, linhas[0], strict=True))
    assert linha["Código"] == "000003" and aba["A2"].number_format == "@"  # zeros à esquerda
    assert linha["Preço médio"] is None and linha["Saldo final"] == 5
    assert linha["Data inicial do saldo"].date() == A[0] and linha["Lead time (dias)"] == 2
    assert linha["Criticidade (XYZ)"] is None  # veio do padrão: continua padrão
    assert linha["Comprabilidade"] == 2  # declarada pelo cliente
    amarelas = {cab[c.column - 1] for c in aba[2] if c.fill.fgColor.rgb in ("00FFF2CC", "FFFFF2CC")}
    assert amarelas == {"Preço médio"}

    sem_md = load_workbook(io.BytesIO(_planilha(client, ws, "sem_dados_mestres").content))["Dados Mestres"]
    assert [c.value for c in sem_md[2]][:4] == ["000040", "1001", None, None]


def test_planilha_corrigida_volta_pela_importacao(client: TestClient, app_engine: Engine) -> None:
    """Ida e volta: baixa a planilha do preço, preenche e importa como Dados Mestres. A pendência
    some, a ABC do período destrava e o resto da linha (unidade, datas, LT) continua igual."""
    ws, ids = semear(app_engine)
    livro = load_workbook(io.BytesIO(_planilha(client, ws, "sem_preco").content))
    aba = livro["Dados Mestres"]
    cab = [c.value for c in aba[1]]
    aba.cell(row=2, column=cab.index("Preço médio") + 1, value=7)
    saida = io.BytesIO()
    livro.save(saida)

    imp = "/api/v1/importacao"
    r = client.post(f"{imp}/arquivos", headers=cabecalhos(ws), data={"dataset": "master_data", "erp": "outro"},
                    files={"arquivo": ("corrigir.xlsx", saida.getvalue(), "application/octet-stream")})
    assert r.status_code == 201, r.text
    aid = r.json()["arquivo_id"]
    colunas = client.get(f"{imp}/arquivos/{aid}/colunas", headers=cabecalhos(ws)).json()["campos"]
    mapa = {c["campo"]: c["coluna"] for c in colunas}
    assert None not in mapa.values()  # todas as colunas do MD reconhecidas pelo nome
    pr = client.post(f"{imp}/arquivos/{aid}/previa", headers=cabecalhos(ws), json={"mapeamento": mapa})
    assert pr.status_code == 200, pr.text
    assert client.post(f"{imp}/arquivos/{aid}/confirmar", headers=cabecalhos(ws),
                       json={"modo": "append"}).status_code == 202

    with app_engine.connect() as conn:
        md = conn.execute(text("SELECT average_price, lead_time_days, initial_stock_date, xyz_source "
                               "FROM material_master_data WHERE material_id = :m"), {"m": ids["000003"]}).one()
        un = conn.execute(text("SELECT unit FROM materials WHERE id = :m"), {"m": ids["000003"]}).scalar_one()
    assert (md[0], md[1], md[2], md[3], un) == (Decimal(7), 2, A[0], "agro_mro_default", "UN")
    d = pronta(client, ws).json()
    p = _por_causa(d)
    assert "sem_preco" not in p and d["travadas_abc"] == 0


def test_permissoes_e_causas_sem_planilha(client: TestClient, app_engine: Engine) -> None:
    ws, _ = semear(app_engine)
    assert pronta(client, ws, "leitura").status_code == 200
    assert _planilha(client, ws, "sem_preco", "leitura").status_code == 403
    for causa in ("nivel_servico_zero", "movimento_invalido", "qualquer"):
        r = _planilha(client, ws, causa)
        assert r.status_code == 404 and r.json()["detail"]["code"] == "sem_planilha"
    with app_engine.begin() as conn:
        conn.execute(text("UPDATE workspaces SET plan_state = 'somente_leitura' WHERE id = :w"), {"w": ws})
    assert _planilha(client, ws, "sem_preco").status_code == 403
    assert pronta(client, ws).status_code == 200


def test_acesso_cruzado(client: TestClient, app_engine: Engine) -> None:
    a, _ = semear(app_engine, "A")
    with Session(app_engine) as db:
        b = criar_espaco(db, "B")
        db.commit()
    with app_engine.begin() as conn:
        conn.execute(text("INSERT INTO materials (workspace_id, code, location) VALUES (:w, '000777', '3001')"),
                     {"w": b})
    da, db_ = pronta(client, a).json(), pronta(client, b).json()
    assert (da["posicoes"], db_["posicoes"]) == (15, 1)
    assert [(p["causa"], [e["code"] for e in p["exemplos"]]) for p in db_["pendencias"]] == [
        ("sem_dados_mestres", ["000777"])]
    # A planilha de B só traz a posição de B (os ids vêm da leitura de B e a consulta filtra o espaço).
    aba = load_workbook(io.BytesIO(_planilha(client, b, "sem_dados_mestres").content))["Dados Mestres"]
    assert [r[0] for r in aba.iter_rows(min_row=2, values_only=True)] == ["000777"]
    assert _planilha(client, b, "sem_preco").status_code == 200  # sem pendência: planilha só com o cabeçalho
    vazia = load_workbook(io.BytesIO(_planilha(client, b, "sem_preco").content))["Dados Mestres"]
    assert vazia.max_row == 1


def test_ficha_traz_o_que_falta_da_posicao(client: TestClient, app_engine: Engine) -> None:
    ws, ids = semear(app_engine)
    pronta(client, ws)  # a ficha lê as classes gravadas pelo cálculo

    def saude(code: str) -> dict:
        r = client.get(f"/api/v1/materials/{ids[code]}/sheet", headers=cabecalhos(ws))
        assert r.status_code == 200, r.text
        return r.json()["data_health"]

    assert saude("000013") == {"causas": ["sem_lead_time"], "abc_travada": False}
    assert saude("000001") == {"causas": [], "abc_travada": False}  # sem preço não trava (22/12/2026)
    assert saude("000003") == {"causas": ["sem_preco"], "abc_travada": False}
    assert saude("000010") == {"causas": [], "abc_travada": False}
    assert saude("000030") == {"causas": ["data_inicial_assumida"], "abc_travada": False}
    assert saude("000031") == {"causas": ["periodo_invalido"], "abc_travada": False}
    assert saude("000040") == {"causas": ["sem_dados_mestres"], "abc_travada": False}
