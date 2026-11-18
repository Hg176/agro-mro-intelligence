"""Harness do E41 (oráculos congelados, só sintéticos), portado de
backend/tests/test_p3_closure_e41.py do protótipo (6b83059).

Mudanças SÓ de harness (MAPA-DE-PORTE §4.4); o fixture não muda:
- FIXTURE aponta para backend/tests/fixtures/ deste repositório (mesmos bytes do PC).
- require_disposable() não exige mais SQLite nem cwd work/2026-10-12_E41: confere
  synthetic_only, do_not_import_into_customer_workspaces e o sha256 do fixture contra o .sha256.
Linhas 22-30 e 39-48 do original copiadas sem alteração.
"""
from datetime import date, timedelta
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace as Row

FIXTURE=Path(__file__).resolve().parents[1]/'fixtures/p3_controlled_e41.json'
MASS=json.loads(FIXTURE.read_text(encoding='utf8'))
CASES=MASS['cases']
KEYS={
 'inverse_normal':('safety_stock','inverse_normal'),'tmea':('safety_stock','tmea'),
 'root_traditional':('safety_stock','root_traditional'),'factor_traditional':('safety_stock','factor_traditional'),
 'es_empirical':('safety_stock','engine'),'pp_traditional':('reorder_point','traditional'),
 'pp_empirical':('reorder_point','engine'),'em_traditional':('maximum_stock','traditional'),
 'agro_mro':('maximum_stock','agro_mro'),'em_empirical':('maximum_stock','engine')}

def require_disposable():
    assert MASS['synthetic_only'] and MASS['do_not_import_into_customer_workspaces']
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest()==FIXTURE.with_suffix('.sha256').read_text().strip()

def inputs(c):
    material=Row(id=1,workspace_id=910041,code=c['id'],location=c['location'],unit=c['master']['unit'])
    md=Row(material_id=1,workspace_id=910041,initial_stock_date=date.fromisoformat(c['start']),
           final_stock_date=date.fromisoformat(c['end']),initial_stock=c['master']['initial_stock'],
           final_stock=c['master']['final_stock'],average_price=c['master']['average_price'],
           registered_on=date(2020,1,1),xyz_criticality='X',opening_balance_timing='before_first_day')
    moves=[Row(id=i,material_id=1,workspace_id=910041,occurred_on=date.fromisoformat(m['date']),
               direction=m['direction'],quantity=D(m['quantity']),unit_price=m['unit_price'],
               source='synthetic_E41',external_system='standard') for i,m in enumerate(c['movements'],1)]
    return material,md,moves
