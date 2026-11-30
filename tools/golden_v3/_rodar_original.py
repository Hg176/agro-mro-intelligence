"""Processo filho do gerar.py: roda os casos no código ORIGINAL do protótipo.

Chamado como:  python -I -B _rodar_original.py <pasta backend do protótipo> <casos.py> <saida.json>
- -I: ignora PYTHON* do ambiente, site do usuário e a pasta do script (o pacote "app" deste
  repositório não entra no sys.path).
- -B / sys.dont_write_bytecode: não grava __pycache__ na pasta do protótipo.
- sys.path fica só com a biblioteca padrão + a pasta backend do protótipo.
Não usar diretamente: rode tools/golden_v3/gerar.py.
"""

import sys

sys.dont_write_bytecode = True

import importlib  # noqa: E402
import importlib.util  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import sysconfig  # noqa: E402


def main(proto_backend: str, casos_path: str, saida: str) -> None:
    stdlib = {os.path.normcase(os.path.abspath(sysconfig.get_paths()[k])) for k in ("stdlib", "platstdlib")}
    sys.path[:] = [proto_backend] + [
        p for p in sys.path
        if p and os.path.normcase(os.path.abspath(p)).startswith(tuple(stdlib)) and "site-packages" not in p
    ]
    assert "app" not in sys.modules
    nomes = ("approved_quantity", "analysis_context", "classifications", "approved_classifications",
             "approved_service", "approved_inventory")
    mods = {n: importlib.import_module("app." + n) for n in nomes}
    raiz = os.path.normcase(os.path.abspath(proto_backend))
    for n, mod in mods.items():
        origem = os.path.normcase(os.path.abspath(mod.__file__))
        assert origem.startswith(raiz), f"{n} veio de {origem}, não do protótipo"
    proibidos = [m for m in sys.modules if m.split(".")[0] in {"sqlalchemy", "fastapi", "pydantic", "starlette"}]
    assert not proibidos, proibidos

    spec = importlib.util.spec_from_file_location("golden_v3_casos", casos_path)
    casos = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(casos)
    resultado = {
        "modulos_carregados": {n: mod.__file__ for n, mod in mods.items()},
        "python": sys.version,
        "casos": casos.rodar_todos(mods),
    }
    with open(saida, "w", encoding="utf-8", newline="\n") as f:
        json.dump(resultado, f, ensure_ascii=False)


if __name__ == "__main__":
    main(*sys.argv[1:4])
