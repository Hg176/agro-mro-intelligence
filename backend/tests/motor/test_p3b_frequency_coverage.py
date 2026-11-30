"""[B2/P-5] Portado de backend/tests/test_p3b_frequency_coverage.py (6b83059): só imports
app.* -> app.motor.* e pytest.approx trocado por igualdade exata (medido: vale no original).

E-39 supplemental synthetic cases, never presented as Alfa transactions.

Frequency oracle is event_count * 365 / inclusive_days. Identical events on a
single day remain distinct; threshold 12/year is not altered for sample coverage.
"""
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace as Row
import pytest
from app.motor.analysis_context import prepare_analysis
from app.motor.approved_classifications import classify_approved
from app.motor.approved_inventory import calculate_approved


@pytest.mark.parametrize('days,events,grade,frequency',[
    (365,12,'P',12),(730,24,'P',12),(365,11,'Q',11),(730,100,'P',50),
])
def test_synthetic_high_frequency_both_directions_same_day(days,events,grade,frequency):
    start=date(2024,1,1);end=start+timedelta(days=days-1)
    material=Row(id=1,workspace_id=90001,code='000-FICTICIO-P3B',location='TESTE',unit='UN')
    md=Row(material_id=1,workspace_id=90001,initial_stock_date=start,final_stock_date=end,
           initial_stock=Decimal(0),final_stock=Decimal(events),opening_balance_timing='before_first_day',
           registered_on=date(2020,1,1),average_price=Decimal(1),xyz_criticality='X')
    moves=[Row(id=i+1,material_id=1,workspace_id=90001,occurred_on=start,direction=d,
               quantity=Decimal(q),source='synthetic_E39',external_system='standard')
           for i,(d,q) in enumerate([('IN',2)]*events+[('OUT',1)]*events)]
    context=prepare_analysis(material,md,moves)
    assert context.available and len(context.movements)==events*2
    result=classify_approved([material],{1:md},{1:moves})[1]
    assert result['output_grade']==grade and result['entry_grade']==grade.lower()
    assert result['output_frequency_year']==result['entry_frequency_year']==frequency
    stock=calculate_approved(context.movements,period_start=start,as_of=end,opening_stock=0,
                             official_stock=events,declared_average_price=1,lead_time_days=1,
                             service_level=Decimal('.5'))
    assert stock['reconciliation_delta']==0
    assert stock['average_stock']==events  # all net inventory arrives on first inclusive day
    assert stock['average_daily_consumption']==events/days  # original: pytest.approx(events/days,abs=1e-10,rel=1e-12); igualdade exata vale
    assert stock['incoming_quantity']==2*events and stock['outgoing_quantity']==events
    # One OUT day, even though the PQR event frequency is high.
    assert stock['tmea_days']==days
