"""P-4: nível de serviço (app.motor.approved_service + matriz V3 de 75 casos).

Portados SEM MUDAR VALOR ESPERADO:
- test_p3_closure_e41.py (6b83059): test_exact_75_service_keys_against_original_v3 (90-96)
  e test_service_domain_and_manual_origin (98-102).
- test_approved_math_p3.py (6b83059): test_service_manual_zero_legacy_unknown_and_private_matrix_missing (179-186).
test_invalid_service_never_becomes_default, test_zero_service_... e test_half_service_... entram
no P-5 porque passam por calculate_approved.
"""
from decimal import Decimal as D

import pytest

from app.motor.approved_service import resolve_approved_service, standard_matrix
from tests.motor.e41 import MASS, require_disposable


def test_exact_75_service_keys_against_original_v3():
    require_disposable()
    actual={r['case']:str(r['service_level']) for r in standard_matrix()['rows']}
    assert set(actual)==set(MASS['service_matrix'])
    for key,expected in MASS['service_matrix'].items():
        resolved=resolve_approved_service(stored_source='default',pqr=key[0],abc=key[1],xyz=key[2])
        assert D(actual[key])==D(expected)==D(str(resolved['effective_value'])),key

@pytest.mark.parametrize('ns,expected', [('0',0),('.5',.5),('.9999',.9999),('.4999',None),('1',None),('-1',None)])
def test_service_domain_and_manual_origin(ns,expected):
    value=resolve_approved_service(stored_value=ns,stored_source='customer',pqr='P',abc='A',xyz='Z')
    assert value['effective_value']==expected
    assert value['source']=='customer'


def test_service_manual_zero_legacy_unknown_and_private_matrix_missing():
    assert resolve_approved_service(stored_source='customer',stored_value=0)['effective_value']==0
    assert resolve_approved_service(stored_source=None,stored_value='.95')['effective_value'] is None
    missing=resolve_approved_service(stored_source='default',pqr='P',abc='A',xyz='X',private_matrix={'PAY':'.99'})
    assert missing['reason']=='matrix_key_missing'
    default=resolve_approved_service(stored_source='default',pqr='P',abc='A',xyz=None)
    assert default['xyz_used']=='X' and default['xyz_original'] is None and default['warnings']
    assert len(standard_matrix()['rows'])==75
