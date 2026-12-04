"""Proveniência: o sha256 de cada arquivo portado bate com o PROVENIENCIA.md; dados e
oráculos batem também com tools/db_parity/ORACLE_MANIFEST.sha256."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MOTOR = ROOT / "backend" / "app" / "motor"
FIXTURES = ROOT / "backend" / "tests" / "fixtures"
PROVENIENCIA = MOTOR / "PROVENIENCIA.md"
MANIFEST = ROOT / "tools" / "db_parity" / "ORACLE_MANIFEST.sha256"
SHA = r"`([0-9a-f]{64})`"
LINHA = re.compile(r"^\| `(backend/[^`]+)` \| `([^`]+)` \| " + SHA + r" \| " + SHA + r" \| " + SHA + r" \| (.+?) \|$")
# Arquivo GERADO (sem original copiado): | `caminho` | gerado por `script` | `sha256` |
LINHA_GERADO = re.compile(r"^\| `(backend/[^`]+)` \| gerado por `([^`]+)` \| " + SHA + r" \|$")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tabela() -> dict[str, dict[str, str]]:
    out = {}
    for linha in PROVENIENCIA.read_text(encoding="utf-8").splitlines():
        m = LINHA.match(linha.strip())
        g = LINHA_GERADO.match(linha.strip())
        if m:
            caminho, origem, commit, pc, portado, alteradas = m.groups()
            registro = {"origem": origem, "commit": commit, "pc": pc, "portado": portado, "alteradas": alteradas}
        elif g:
            caminho, script, portado = g.groups()
            registro = {"origem": script, "commit": None, "pc": None, "portado": portado, "alteradas": "gerado"}
        else:
            continue
        assert caminho not in out, f"linha duplicada para {caminho}"
        out[caminho] = registro
    return out


def _manifesto() -> dict[str, str]:
    out = {}
    for linha in MANIFEST.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        sha, caminho = linha.split(maxsplit=1)
        out[caminho.lstrip("*")] = sha
    return out


def _rastreados() -> list[Path]:
    """Tudo que precisa de linha: módulos .py do motor (menos __init__), dados e fixtures."""
    arquivos = [p for p in MOTOR.glob("*.py") if p.name != "__init__.py"]
    arquivos += [p for p in (MOTOR / "data").glob("*") if p.is_file()]
    arquivos += [p for p in FIXTURES.glob("*") if p.is_file()]
    return sorted(arquivos)


def test_tabela_tem_linhas() -> None:
    assert "backend/app/motor/approved_quantity.py" in _tabela()


@pytest.mark.parametrize("path", _rastreados(), ids=lambda p: p.name)
def test_sha256_do_disco_bate_com_a_proveniencia(path: Path) -> None:
    rel = path.relative_to(ROOT).as_posix()
    tabela = _tabela()
    assert rel in tabela, f"{rel} sem linha no PROVENIENCIA.md"
    linha = tabela[rel]
    assert _sha(path) == linha["portado"], rel
    if path.suffix == ".py" and linha["alteradas"] == "nenhuma":
        # porte sem mudança: igual ao blob do commit 6b83059
        assert linha["portado"] == linha["commit"], rel


def test_dados_e_oraculos_batem_com_o_manifesto() -> None:
    # Laço (não parametrize): sem dados ainda, a lista vazia não pode virar teste pulado.
    manifesto, tabela = _manifesto(), _tabela()
    for path in (p for p in _rastreados() if p.suffix != ".py"):
        rel = path.relative_to(ROOT).as_posix()
        assert rel in manifesto, f"{rel} fora do ORACLE_MANIFEST.sha256"
        assert manifesto[rel] == _sha(path) == tabela[rel]["portado"], rel


def test_manifesto_nao_cita_arquivo_inexistente() -> None:
    for rel in _manifesto():
        assert (ROOT / rel).is_file(), rel


def test_matriz_v3_em_memoria_igual_ao_arquivo_e_isolada() -> None:
    """Opção b (04/12/2026): a matriz é lida uma vez; cada chamada recebe uma cópia."""
    import json

    from app.motor.approved_service import standard_matrix

    arquivo = json.loads((ROOT / "backend/app/motor/data/approved_service_levels_v3.json").read_text(encoding="utf-8"))
    primeira = standard_matrix()
    assert primeira == arquivo
    primeira["rows"].clear()
    assert standard_matrix() == arquivo
