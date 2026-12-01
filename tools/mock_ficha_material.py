"""Gera o mock da ficha do material a partir do SERVIÇO REAL (sem banco).

    .venv/Scripts/python.exe tools/mock_ficha_material.py      (da raiz do repositório)

Roda app.services.ficha_material.montar_ficha sobre a massa sintética do Laboratório R01
(backend/tests/motor/massa_lab.py) e grava frontend/src/mocks/dados/fichaMaterial.json, com a
forma e os números da rota GET /api/v1/materials/{id}/sheet. As fotos ficam de fora (lista vazia):
o handler do mock as guarda em memória. Rode de novo sempre que a resposta da rota mudar.

Variantes:
- almox01_protecao: perfil salvo "Maior proteção" (como no protótipo da ficha): abaixo do PP;
- almox01_motor: perfil salvo "Motor Agro MRO": dentro dos limites;
- almox01_sem_perfil: sem perfil salvo (Motor como padrão de leitura);
- almox01_sem_lt: sem LT, termômetro parcial (ES/PP/EM NC com motivo);
- almox02: ALMOX-02, saldo negativo;
- sem_md: Dados Mestres sem datas, parte calculada indisponível.
Dados fictícios.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace as Row

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))

from app.services.analise_material import populacao_de  # noqa: E402
from app.services.ficha_material import montar_ficha  # noqa: E402
from tests.motor import massa_lab as L  # noqa: E402

DESTINO = RAIZ / "frontend" / "src" / "mocks" / "dados" / "fichaMaterial.json"


def _parametros(**troca):
    # NS com origem "default" (vai para a matriz), como no lab.py e no mock da análise.
    return {k: Row(**{**vars(v), "service_level": None, **troca}) for k, v in L.PARAMETERS.items()}


def main() -> None:
    movimentos = defaultdict(list, L.MOVEMENTS)
    a1, a6 = L.MATERIALS[0], L.MATERIALS[5]

    def ficha(material, *, masters=L.MASTERS, **troca):
        return montar_ficha(populacao_de(L.MATERIALS, masters, movimentos, _parametros(**troca)), material, [])

    sem_datas = {**L.MASTERS, a1.id: Row(**{**vars(L.MASTERS[a1.id]), "initial_stock_date": None,
                                            "final_stock_date": None})}
    saida = {
        "_origem": "tools/mock_ficha_material.py (serviço real sobre a massa do Laboratório R01)",
        "almox01_protecao": ficha(a1, selected_scenario="protection"),
        "almox01_motor": ficha(a1, selected_scenario="engine"),
        "almox01_sem_perfil": ficha(a1, selected_scenario=None),
        "almox01_sem_lt": ficha(a1, selected_scenario="protection", lead_time_days=None),
        "almox02": ficha(a6, selected_scenario="protection"),
        "sem_md": ficha(a1, masters=sem_datas, selected_scenario="protection"),
    }
    DESTINO.write_text(json.dumps(saida, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8",
                       newline="\n")
    print(f"gravado {DESTINO.relative_to(RAIZ)} ({DESTINO.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
