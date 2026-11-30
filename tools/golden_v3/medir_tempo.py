"""Medição de tempo do motor portado (app.motor). NÃO é teste e não roda no CI.

    python tools/golden_v3/medir_tempo.py              # 1.000 itens x 365 dias
    python tools/golden_v3/medir_tempo.py --itens 200 --dias 365

1.000 posições SKU + Local sintéticas, uma coorte (mesmas datas de MD), 365 dias de movimento
cada (saídas em ~40% dos dias, entradas a cada ~30 dias), semente fixa. Roda, como a ficha:
prepare_analysis (por item) -> classify_approved (coorte inteira) -> resolve_approved_service
(por item) -> calculate_approved (por item). Mostra o tempo por etapa, o total e por item.
"""

from __future__ import annotations

import argparse
import platform
import random
import sys
import time
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace as Row

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.motor.analysis_context import prepare_analysis  # noqa: E402
from app.motor.approved_classifications import classify_approved  # noqa: E402
from app.motor.approved_inventory import calculate_approved  # noqa: E402
from app.motor.approved_service import resolve_approved_service  # noqa: E402

WS = 990001


def massa(itens: int, dias: int, semente: int = 20261118):
    rnd = random.Random(semente)
    start = date(2025, 1, 1)
    end = start + timedelta(days=dias - 1)
    mats, mds, movs = [], {}, {}
    for i in range(1, itens + 1):
        mats.append(Row(id=i, workspace_id=WS, code=f"{i:06}", location="SINT", unit="UN"))
        mds[i] = Row(material_id=i, workspace_id=WS, initial_stock_date=start, final_stock_date=end,
                     initial_stock=Decimal(50), final_stock=Decimal(rnd.randint(0, 80)),
                     average_price=Decimal(rnd.randint(1, 5000)) / 10, registered_on=date(2020, 1, 1),
                     xyz_criticality=rnd.choice("XYZ"), xyz_source="customer", purchasability=rnd.randint(1, 3),
                     purchasability_source="customer", customer_abc=None, opening_balance_timing="before_first_day",
                     lead_time_days=None, maximum_stock=None)
        lista, mid = [], 1
        for n in range(dias):
            dia = start + timedelta(days=n)
            if rnd.random() < 0.4:
                lista.append(Row(id=mid, material_id=i, workspace_id=WS, occurred_on=dia, direction="OUT",
                                 quantity=Decimal(rnd.randint(1, 6)), unit_price=None, source="sintetico",
                                 external_system="standard"))
                mid += 1
            if n % 30 == 0:
                lista.append(Row(id=mid, material_id=i, workspace_id=WS, occurred_on=dia, direction="IN",
                                 quantity=Decimal(rnd.randint(10, 60)), unit_price=None, source="sintetico",
                                 external_system="standard"))
                mid += 1
        movs[i] = lista
    return mats, mds, movs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--itens", type=int, default=1000)
    ap.add_argument("--dias", type=int, default=365)
    a = ap.parse_args()

    t0 = time.perf_counter()
    mats, mds, movs = massa(a.itens, a.dias)
    t_massa = time.perf_counter() - t0
    n_movs = sum(len(v) for v in movs.values())

    t = {}
    t0 = time.perf_counter()
    ctxs = {m.id: prepare_analysis(m, mds[m.id], movs[m.id], None, require_parameters=False) for m in mats}
    t["prepare_analysis"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    classes = classify_approved(mats, mds, movs, None, historical_consumption=None)
    t["classify_approved"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    servicos = {}
    for m in mats:
        c = classes[m.id]
        servicos[m.id] = resolve_approved_service(stored_value=None, stored_source="default", pqr=c["output_grade"],
                                                  abc=c["abc_consumption"], xyz=mds[m.id].xyz_criticality,
                                                  private_matrix=None, matrix_version=None)
    t["resolve_approved_service"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    calculados = 0
    for m in mats:
        ctx, md, ns = ctxs[m.id], mds[m.id], servicos[m.id]
        r = calculate_approved(ctx.movements, period_start=md.initial_stock_date, as_of=md.final_stock_date,
                               opening_stock=md.initial_stock, official_stock=md.final_stock,
                               declared_average_price=md.average_price, lead_time_days=15,
                               service_level=ns["effective_value"], service_level_resolution=ns,
                               review_period_days=30, package_multiple=None, lead_time_std_dev=Decimal("3"),
                               selected_scenario="engine", manual_safety_stock=None, manual_reorder_point=None,
                               manual_maximum_stock=None, quantity_nature="inteiro", fractional_step=None,
                               declared_unit=None, protection_safety_stock=None, protection_horizon_days=None,
                               protection_reference=None, source_complete=False, physical_only=False)
        calculados += r["status"] == "calculated"
    t["calculate_approved"] = time.perf_counter() - t0

    total = sum(t.values())
    print(f"máquina: {platform.platform()} | Python {platform.python_version()} | {platform.processor() or '?'}")
    print(f"massa: {a.itens} itens x {a.dias} dias, {n_movs} movimentos (gerada em {t_massa:.2f} s, fora do total)")
    for k, v in t.items():
        print(f"  {k:26s} {v:8.3f} s   {1000 * v / a.itens:8.3f} ms/item")
    print(f"  {'TOTAL':26s} {total:8.3f} s   {1000 * total / a.itens:8.3f} ms/item")
    print(f"itens com status calculated: {calculados}/{a.itens}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
