"""P-5: parte PURA de backend/tests/test_p3_closure_e41.py (6b83059), sem mudar valor esperado:
- test_frozen_independent_motor_oracles (86-88), nos 42 casos do fixture
- test_all_frequency_boundaries_no_event_dedup (104-116)
- test_n_boundary_precedence_and_release (118-125)
- test_abc_ties_are_deterministic_and_thresholds_exact (127-138)
- test_automatic_maximum_floor_preserves_selected_and_manual_reorder (220-229)
Os testes com client (API/banco) ficam para o P-8.
"""
from datetime import timedelta
from decimal import Decimal as D
from types import SimpleNamespace as Row

import pytest

from app.motor.approved_classifications import classify_approved
from tests.motor.e41 import CASES, compare, direct, inputs


@pytest.mark.parametrize('c',CASES,ids=[c['name'] for c in CASES])
def test_frozen_independent_motor_oracles(c):
    compare(c,direct(c),'motor')

@pytest.mark.parametrize('days,counts,grades',[(365,[0,2,3,11,12],['S','R','Q','Q','P']),
    (730,[0,5,6,23,24],['S','R','Q','Q','P'])])
def test_all_frequency_boundaries_no_event_dedup(days,counts,grades):
    for count,grade in zip(counts,grades):
        material,md,moves=inputs(CASES[0]);md.final_stock_date=md.initial_stock_date+timedelta(days=days-1)
        # One IN keeps zero-OUT source valid; the inverse position tests zero IN.
        for direction in ('OUT','IN'):
            moves=[Row(id=i+1,workspace_id=910041,material_id=1,occurred_on=md.initial_stock_date,direction=direction,
                       quantity=D(1),source='synthetic_E41',external_system='standard') for i in range(count)]
            moves.append(Row(id=count+1,workspace_id=910041,material_id=1,occurred_on=md.initial_stock_date,
                             direction='IN' if direction=='OUT' else 'OUT',quantity=D(1),source='synthetic_E41',external_system='standard'))
            result=classify_approved([material],{1:md},{1:moves})[1]
            assert result['output_grade' if direction=='OUT' else 'entry_grade']==(grade if direction=='OUT' else grade.lower())

@pytest.mark.parametrize('age,output,expected',[(179,False,'N'),(180,False,'D'),(179,True,'C')])
def test_n_boundary_precedence_and_release(age,output,expected):
    material,md,moves=inputs(CASES[0]);md.registered_on=md.final_stock_date-timedelta(days=age)
    moves=[m for m in moves if output or m.direction=='IN']
    result=classify_approved([material],{1:md},{1:moves})[1]
    assert result['abc_consumption']==expected
    if expected=='N':assert result['output_grade']=='N' and result['entry_grade']=='n'
    if expected=='D':assert result['output_grade']=='S'

def test_abc_ties_are_deterministic_and_thresholds_exact():
    # Totals 100: 40+40=80, +15=95, +5=100. Input order reversed deliberately.
    mats=[];masters={};grouped={}
    for i,amount in enumerate([40,40,15,5,0],1):
        m,md,moves=inputs(CASES[0]);m.id=i;m.code=f'{i:03}';md.material_id=i
        md.average_price=D(1);md.final_stock_date=md.initial_stock_date+timedelta(days=99)
        mv=moves[0];mv.material_id=i;mv.direction='OUT' if amount else 'IN';mv.quantity=D(amount or 1)
        mats.append(m);masters[i]=md;grouped[i]=[mv]
    classified=classify_approved(list(reversed(mats)),masters,grouped)
    assert [classified[i]['abc_consumption'] for i in range(1,6)]==['A','A','B','C','D']
    assert classified[1]['cumulative_share']==.4 and classified[2]['cumulative_share']==.8
    assert classified[3]['cumulative_share']==.95

def test_automatic_maximum_floor_preserves_selected_and_manual_reorder():
    from copy import deepcopy
    # Independent explicit oracle derived before execution from case001:
    # Q(LT)=6, Q(R)=10 -> automatic selected16, PP manual100 -> effective100.
    c=deepcopy(CASES[0]);c['parameters']['manual_reorder_point']='100'
    result=direct(c)
    assert result['reorder_point']==100 and result['selected_sources']['reorder_point']=='client'
    assert result['maximum_selected']==16 and result['maximum_stock']==100
    assert result['selected_sources']['maximum_stock']=='engine' and not result['manual_conflict']
    assert next(m['raw_value'] for m in result['calculation_methods']['maximum_stock'] if m['key']=='traditional')==102
