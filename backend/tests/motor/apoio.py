"""Apoio dos testes do motor (sem banco).

inputs(): copiado SEM MUDAR VALORES de backend/tests/test_analysis_context.py:13-24 do
protótipo (6b83059). Foi separado para que os testes do motor não importem o módulo de
teste original, que depende do legado (analytics, workspace_rules).
"""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace as Row


def inputs():
    material = Row(id=1, workspace_id=10, code="00001", location="A", unit="UN")
    master = Row(material_id=1, workspace_id=10, initial_stock_date=date(2026, 1, 1),
                 final_stock_date=date(2026, 1, 31), registered_on=None, average_price=Decimal("10"),
                 initial_stock=Decimal("50"), xyz_criticality="X", xyz_source="agro_mro_default",
                 purchasability=3, purchasability_source="agro_mro_default", customer_abc=None)
    moves = [Row(id=i+1, material_id=1, workspace_id=10, occurred_on=day, direction="OUT",
                 quantity=Decimal(quantity), unit_price=None, source="table", external_system="standard",
                 external_type="OUT", mapping_version=1, fingerprint=f"source-line-{i+1}")
             for i, (day, quantity) in enumerate(((date(2025,12,31),"100"), (date(2026,1,1),"2"),
                        (date(2026,1,31),"3"), (date(2026,2,1),"200")))]
    return material, master, moves
