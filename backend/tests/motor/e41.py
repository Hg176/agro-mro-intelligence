"""Harness do E41 (oráculos congelados, só sintéticos), portado de
backend/tests/test_p3_closure_e41.py do protótipo (6b83059).

Mudanças SÓ de harness (MAPA-DE-PORTE §4.4); o fixture não muda:
- FIXTURE aponta para backend/tests/fixtures/ deste repositório (mesmos bytes do PC).
- require_disposable() não exige mais SQLite nem cwd work/2026-10-12_E41: confere
  synthetic_only, do_not_import_into_customer_workspaces e o sha256 do fixture contra o .sha256.
- compare() grava e41-comparisons.jsonl em backend/reports/ (no original: no cwd). O arquivo
  é recriado uma vez por sessão de teste (no original, só acumulava).
- tolerancia_e41(): a regra de comparação do raw (linhas 62-63 do original), exposta para os
  testes portados de test_approved_math_p3.py que usavam pytest.approx (decisão 4 do B2).
Linhas 22-30, 39-48 e 50-84 do original copiadas sem alteração além das citadas.
"""
from datetime import date, timedelta
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace as Row

from app.motor.analysis_context import prepare_analysis
from app.motor.approved_inventory import calculate_approved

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

REPORTS=Path(__file__).resolve().parents[2]/'reports'
REPORTS.mkdir(exist_ok=True)
(REPORTS/'e41-comparisons.jsonl').unlink(missing_ok=True)

def tolerancia_e41(expected,observed):
    """Mesma regra de test_p3_closure_e41.py:62-63 (6b83059), declarada no fixture
    (tolerance.raw_absolute 1e-9, raw_relative 1e-12), em Decimal. Só para raw_value."""
    delta=abs(D(str(expected))-D(str(observed)))
    return delta<=max(D(MASS['tolerance']['raw_absolute']),abs(D(str(expected)))*D(MASS['tolerance']['raw_relative']))

def direct(c):
    material,md,moves=inputs(c); ctx=prepare_analysis(material,md,moves)
    assert ctx.available
    return calculate_approved(ctx.movements,period_start=md.initial_stock_date,as_of=md.final_stock_date,
        opening_stock=md.initial_stock,official_stock=md.final_stock,declared_average_price=md.average_price,**c['parameters'])

def compare(c,result,layer):
    require_disposable()
    checks=[]
    def check(metric,expected,observed,exact=False):
        if expected is None or observed is None or isinstance(expected,bool):ok=expected==observed;delta=None
        else:
            delta=abs(D(str(expected))-D(str(observed)))
            ok=delta==0 if exact else delta<=max(D('1e-9'),abs(D(str(expected)))*D('1e-12'))
        checks.append({'case':c['id'],'name':c['name'],'layer':layer,'metric':metric,'expected':expected,
                       'observed':observed,'delta':str(delta) if delta is not None else None,'exact':exact,'passed':ok})
    for k,v in c['expected']['physical'].items():check(k,v,result[k],k=='observation_days')
    for name,v in c['expected']['raw_methods'].items():
        if name in KEYS:
            family,key=KEYS[name];row=next(m for m in result['calculation_methods'][family] if m['key']==key)
        else:
            row=next(m for m in result['additional_maximum_methods'] if m['key']==name)
            assert row['selection_scope']=='comparison_only'
        assert row['applicability']=='not_evaluated'
        check('raw:'+name,v,row['raw_value'])
        check('applied:'+name,c['expected']['applied_methods'][name],row['value'],True)
        assert row['available']==(row['value'] is not None)
        if row['value'] is None:assert row['reason']
    for k,v in c['expected']['selected'].items():check(k,v,result[k],True)
    check('quantum',c['expected']['quantum'],result['quantity_policy']['quantum'],True)
    assert result['applicability']=='not_evaluated'
    with (REPORTS/'e41-comparisons.jsonl').open('a',encoding='utf8') as f:
        for row in checks:f.write(json.dumps(row,ensure_ascii=False)+'\n')
    failed=[r for r in checks if not r['passed']]
    assert not failed,failed
