"""Golden Master V3: o app.motor portado reproduz o V3 ORIGINAL do Sander bit a bit.

O oráculo (backend/tests/fixtures/golden_master_v3.json) foi gerado por tools/golden_v3/gerar.py
rodando os MESMOS casos (tools/golden_v3/casos.py) no código original do protótipo (6b83059).
Conferência exata, campo a campo (decisão 4 do B2): Decimal por str, float por float.hex(),
str/None/bool/int por ==. Sem tolerância nenhuma.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.motor import (
    analysis_context,
    approved_classifications,
    approved_inventory,
    approved_quantity,
    approved_service,
    classifications,
)
from tools.golden_v3 import casos

GOLDEN = Path(__file__).resolve().parents[1] / "fixtures" / "golden_master_v3.json"
ORACULO = json.loads(GOLDEN.read_text(encoding="utf-8"))
MODS = {"approved_quantity": approved_quantity, "analysis_context": analysis_context,
        "classifications": classifications, "approved_classifications": approved_classifications,
        "approved_service": approved_service, "approved_inventory": approved_inventory}
FUNCOES = casos.funcoes(MODS)
CASOS = {c["nome"]: c for c in casos.todos_os_casos()}


def diferencas(esperado, obtido, caminho="$", out=None, limite=20):
    out = [] if out is None else out
    if len(out) >= limite:
        return out
    if isinstance(esperado, dict) and isinstance(obtido, dict) and set(esperado) == set(obtido) == {"f"}:
        if esperado != obtido:
            a, b = float.fromhex(esperado["f"]), float.fromhex(obtido["f"])
            out.append(f"{caminho}: esperado float {a!r} ({esperado['f']}), obtido float {b!r} ({obtido['f']})")
        return out
    if isinstance(esperado, dict) and isinstance(obtido, dict):
        for k in sorted(set(esperado) | set(obtido), key=str):
            if k not in obtido:
                out.append(f"{caminho}.{k}: esperado {esperado[k]!r}, obtido <ausente>")
            elif k not in esperado:
                out.append(f"{caminho}.{k}: esperado <ausente>, obtido {obtido[k]!r}")
            else:
                diferencas(esperado[k], obtido[k], f"{caminho}.{k}", out, limite)
    elif isinstance(esperado, list) and isinstance(obtido, list):
        if len(esperado) != len(obtido):
            out.append(f"{caminho}: tamanho esperado {len(esperado)}, obtido {len(obtido)}")
        for i, (a, b) in enumerate(zip(esperado, obtido)):
            diferencas(a, b, f"{caminho}[{i}]", out, limite)
    elif type(esperado) is not type(obtido) or esperado != obtido:
        out.append(f"{caminho}: esperado {esperado!r}, obtido {obtido!r}")
    return out


def test_oraculo_veio_do_original_6b83059() -> None:
    assert ORACULO["formato"] == "agro-mro-golden-master-v3/1"
    assert ORACULO["origem"]["commit"] == "6b83059"
    assert ORACULO["total_casos"] == len(ORACULO["casos"]) >= 60
    for rel, sha in ORACULO["origem"]["arquivos"].items():
        assert len(sha["sha256_commit"]) == 64, rel


def test_casos_do_codigo_sao_os_mesmos_do_oraculo() -> None:
    assert list(CASOS) == list(ORACULO["casos"])


def test_42_casos_do_e41_estao_no_golden() -> None:
    assert sum(n.startswith("e41_") for n in ORACULO["casos"]) == 42


def test_comparador_acusa_diferenca_de_um_ulp() -> None:
    a = casos.serializar({"x": 0.1, "d": __import__("decimal").Decimal("1.0")})
    b = casos.serializar({"x": 0.1 + 2**-56, "d": __import__("decimal").Decimal("1.00")})
    assert diferencas(a, a) == []
    assert len(diferencas(a, b)) == 2


@pytest.mark.parametrize("nome", list(ORACULO["casos"]))
def test_golden_master_v3_igualdade_exata(nome: str) -> None:
    obtido = json.loads(json.dumps(casos.executar(CASOS[nome], FUNCOES), ensure_ascii=False))
    difs = diferencas(ORACULO["casos"][nome], obtido)
    assert difs == [], f"caso {nome}: " + "\n".join(difs)
