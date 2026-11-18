"""Guarda: backend/app/motor/ é motor puro (sem banco, sem HTTP, sem modelos).

Verificado pela AST de cada arquivo .py do pacote, incluindo imports dentro de função.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

MOTOR_DIR = Path(__file__).resolve().parents[2] / "app" / "motor"
PROIBIDOS_EXTERNOS = {"sqlalchemy", "fastapi", "pydantic", "pydantic_settings", "starlette", "alembic", "psycopg"}
PROIBIDOS_APP = ("app.db", "app.api", "app.models", "app.core", "app.main")


def _arquivos() -> list[Path]:
    return sorted(MOTOR_DIR.rglob("*.py"))


def _imports(path: Path, base: Path = MOTOR_DIR) -> list[str]:
    """Nomes absolutos importados (imports relativos resolvidos a partir de app.motor)."""
    pacote = ["app", "motor", *path.relative_to(base).parent.parts]
    nomes: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            nomes.extend(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                pai = pacote[: len(pacote) - (node.level - 1)]
                alvo = ".".join(pai + ([node.module] if node.module else []))
                nomes.append(alvo)
                if not node.module:
                    nomes.extend(f"{alvo}.{a.name}" for a in node.names)
            else:
                nomes.append(node.module or "")
        elif isinstance(node, ast.Call) and getattr(node.func, "id", None) == "__import__":
            nomes.append("<__import__ dinâmico>")
    return nomes


def test_ha_modulos_no_motor() -> None:
    assert (MOTOR_DIR / "approved_quantity.py").is_file()


def _proibidos(path: Path, base: Path = MOTOR_DIR) -> list[str]:
    ruins = []
    for nome in _imports(path, base):
        raiz = nome.split(".")[0]
        if raiz in PROIBIDOS_EXTERNOS or nome == "<__import__ dinâmico>":
            ruins.append(nome)
        elif nome == "app" or (nome.startswith("app.") and not nome.startswith("app.motor")):
            ruins.append(nome)
        elif any(nome == p or nome.startswith(p + ".") for p in PROIBIDOS_APP):
            ruins.append(nome)
    return ruins


@pytest.mark.parametrize("path", _arquivos(), ids=lambda p: p.name)
def test_motor_nao_importa_banco_http_nem_modelos(path: Path) -> None:
    assert _proibidos(path) == [], f"{path.name} importa {_proibidos(path)}"


def test_guarda_reprova_import_proibido(tmp_path: Path) -> None:
    """Controle do próprio guarda: arquivo sintético (fora do pacote) com imports proibidos."""
    base = tmp_path / "motor"
    base.mkdir()
    falso = base / "sintetico.py"
    falso.write_text(
        "import sqlalchemy\nfrom ..db import base\nfrom app.models import Workspace\n"
        "import pydantic\nfrom starlette import status\nimport app\n"
        "def f():\n    from fastapi import APIRouter\n",
        encoding="utf-8",
    )
    assert _proibidos(falso, base) == [
        "sqlalchemy", "app.db", "app.models", "pydantic", "starlette", "app", "fastapi"
    ]
    ok = base / "ok.py"
    ok.write_text("from .approved_quantity import decimal_value\nfrom decimal import Decimal\n", encoding="utf-8")
    assert _proibidos(ok, base) == []
