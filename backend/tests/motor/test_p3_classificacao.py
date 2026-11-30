"""P-3: ABC/PQR/N aprovados (app.motor.approved_classifications).

Portados SEM MUDAR VALOR ESPERADO de backend/tests/test_approved_math_p3.py (6b83059):
- test_n_released_by_prior_consumption_future_excluded_and_invalid_prior_not_evidence (189-201)
- test_abc_cuts_cost_and_pqr_count_same_day_legitimate_events (204-224)
- test_abc_separates_declared_period_cohorts_and_missing_member_blocks_cohort (227-236)
Mudança só de harness: inputs() vem de tests.motor.apoio (no original, de test_analysis_context).
test_p3b_frequency_coverage.py entra no P-5, porque também chama calculate_approved.
"""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace as Row

from app.motor.approved_classifications import classify_approved
from tests.motor.apoio import inputs


def test_n_released_by_prior_consumption_future_excluded_and_invalid_prior_not_evidence():
    material,master,moves=inputs()
    master.registered_on=date(2026,1,30)
    r=classify_approved([material],{1:master},{1:moves})[1]
    assert r['n_state']=='released_by_consumption' and r['abc_consumption']=='C'
    assert r['n_evidence_ids']==[1,2,3]  # February excluded
    for m in moves[1:3]: m.direction='IN'
    moves[0].quantity=Decimal('-100')
    r=classify_approved([material],{1:master},{1:moves})[1]
    assert r['abc_consumption']=='N' and r['output_grade']=='N' and r['entry_grade']=='n'
    moves[0].quantity=Decimal('100')
    r=classify_approved([material],{1:master},{1:moves})[1]
    assert r['abc_consumption']=='D' and r['output_grade']=='S' and r['entry_grade']=='p'


def test_abc_cuts_cost_and_pqr_count_same_day_legitimate_events():
    materials=[];masters={};movements={}
    for i,(total,cost,count) in enumerate(((80,1,12),(15,1,3),(5,1,2),(0,0,0)),1):
        m,md,example=inputs();m.id=i;m.code=str(i);md.material_id=i
        md.initial_stock_date=date(2025,1,1);md.final_stock_date=date(2025,12,31);md.average_price=Decimal(cost)
        seq=[]
        for j in range(count or 1):
            v=Row(**vars(example[1]));v.id=i*100+j;v.material_id=i;v.occurred_on=date(2025,1,1)
            # Exact finite source quantities: 80 / 12 is a repeating Decimal
            # whose rounded sum can exceed 80, so it is not a boundary oracle.
            v.quantity=Decimal(total-count+1 if j == 0 else 1) if count else Decimal(1)
            v.direction='OUT' if count else 'IN';seq.append(v)
        assert sum((v.quantity for v in seq if v.direction == 'OUT'), Decimal(0)) == total
        materials.append(m);masters[i]=md;movements[i]=seq
    r=classify_approved(materials,masters,movements)
    assert [r[i]['abc_consumption'] for i in r]==['A','B','C','D']
    assert [r[i]['output_grade'] for i in r]==['P','Q','R','S']
    masters[1].average_price=None
    r=classify_approved(materials,masters,movements)
    assert r[1]['abc_consumption'] is None and r[1]['output_grade']=='P'
    assert all(v['abc_consumption'] is None for v in r.values())  # denominator is incomplete


def test_abc_separates_declared_period_cohorts_and_missing_member_blocks_cohort():
    a,ma,am=inputs();b,mb,bm=inputs();b.id=2;b.code='00002';mb.material_id=2
    for m in bm:m.material_id=2;m.id+=100
    mb.initial_stock_date=date(2026,1,2)
    r=classify_approved([a,b],{1:ma,2:mb},{1:am,2:bm})
    assert r[1]['cohort_members']==[1] and r[2]['cohort_members']==[2]
    assert r[1]['abc_consumption']==r[2]['abc_consumption']=='C'
    mb.initial_stock_date=ma.initial_stock_date
    r=classify_approved([a,b],{1:ma,2:mb},{1:am,2:[]})
    assert r[1]['abc_consumption'] is None and r[1]['reason']=='abc_cohort_incomplete'
