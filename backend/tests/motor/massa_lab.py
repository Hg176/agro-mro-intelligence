"""Massa sintética do Laboratório de Planejamento R01 (lab.py), sem banco e sem HTTP.

Dados copiados SEM MUDAR VALORES de lab.py (zip Agro_MRO_Laboratorio_Planejamento_R01,
sha256 do zip 399ec7e7…20a0): 6 materiais fictícios do workspace 42, setembro de 2026,
saídas [0,0,2,0,5,0,1,0,0,4]×3 e entradas de 8 nos dias 1, 11 e 21. O material 6 tem o
mesmo código do 1 (000100) em outro local (ALMOX-02), com saldo oficial −2.

calcular() repete lab._calculate sem o Pydantic (ApprovedAnalysisIn), que fica fora do motor:
os parâmetros chegam já validados como dicionário. Nada de dado de cliente.
"""
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace as Row

from app.motor.analysis_context import MASTER_FIELDS, MOVEMENT_FIELDS, fields, prepare_analysis
from app.motor.approved_classifications import classify_approved
from app.motor.approved_inventory import calculate_approved, window_quantile
from app.motor.approved_material_sheet import project_fields
from app.motor.approved_service import resolve_approved_service
from app.motor.approved_temporal import build_temporal

START, END = date(2026, 9, 1), date(2026, 9, 30)
SERVICE_CONTRACT_VERSION = "lab-r01-sem-pydantic"
BASE = {'lead_time_days': 5, 'review_period_days': 10, 'lead_time_std_dev': Decimal('2'),
        'package_multiple': None, 'service_level': None, 'selected_scenario': 'engine',
        'quantity_nature': 'inteiro', 'declared_unit': 'UN', 'fractional_step': None,
        'manual_safety_stock': None, 'manual_reorder_point': None, 'manual_maximum_stock': None,
        'protection_safety_stock': None, 'protection_horizon_days': None, 'protection_reference': None,
        'source_complete': False}


def _montar():
    materials, masters, movements, parameters = [], {}, {}, {}
    for ident, cost in enumerate((25, Decimal('50')/3, Decimal('25')/3, Decimal('25')/6, Decimal('5')/6, 25), 1):
        location = 'ALMOX-02' if ident == 6 else 'ALMOX-01'
        code = '000100' if ident == 6 else f'{ident*100:06}'
        material = Row(id=ident, workspace_id=42, code=code, location=location, unit='UN',
                       short_description='Rolamento fictício' if ident in (1, 6) else f'Complemento sintético {ident}')
        materials.append(material)
        opening, official = (10, -2) if ident == 6 else (22, 10)
        masters[ident] = Row(id=ident, workspace_id=42, material_id=ident, registered_on=date(2020, 1, 1),
            initial_stock=Decimal(opening), final_stock=Decimal(official), initial_stock_date=START,
            final_stock_date=END, opening_balance_timing='before_movements', average_price=Decimal(cost),
            maximum_stock=Decimal(25), customer_abc=None, xyz_criticality='Y', xyz_source='customer',
            purchasability=3, purchasability_source='customer', lead_time_days=5)
        rows = []
        for day, q in enumerate([0, 0, 2, 0, 5, 0, 1, 0, 0, 4]*3):
            if q:
                rows.append(Row(id=ident*100+len(rows)+1, workspace_id=42, material_id=ident,
                    occurred_on=START+timedelta(days=day), direction='OUT', quantity=Decimal(q),
                    unit_price=None, source='synthetic_lab', external_system='standard', external_type=None,
                    mapping_version=None, fingerprint=None))
        for day in (0, 10, 20):
            rows.append(Row(id=ident*100+len(rows)+1, workspace_id=42, material_id=ident,
                occurred_on=START+timedelta(days=day), direction='IN', quantity=Decimal(8),
                unit_price=Decimal(99), source='synthetic_lab', external_system='standard', external_type=None,
                mapping_version=None, fingerprint=None))
        movements[ident] = rows
        parameters[ident] = Row(workspace_id=42, material_id=ident, service_level_source='default',
            **{k: v for k, v in BASE.items() if k != 'source_complete'})
    return materials, masters, movements, parameters


MATERIALS, MASTERS, MOVEMENTS, PARAMETERS = _montar()
CLASSES = classify_approved(MATERIALS, MASTERS, MOVEMENTS)


def calcular(ident=1, parametros=None, *, xyz='Y', ns_mode='matrix'):
    """lab._calculate sem Pydantic: mesma ordem de chamadas ao motor e mesmas regras de NS."""
    material = next(m for m in MATERIALS if m.id == ident)
    md, classes, stored = MASTERS[ident], CLASSES[ident], PARAMETERS[ident]
    requested = dict(parametros or {})
    effective = {**BASE, **requested}
    if ns_mode == 'matrix' and effective['service_level'] is not None:
        raise ValueError('No modo matriz, retire o valor manual de NS ou escolha Propor NS manual.')
    if ns_mode == 'manual' and effective['service_level'] is None:
        raise ValueError('Informe o NS da proposta manual; ausência não equivale a zero.')
    service = resolve_approved_service(stored_source='customer' if ns_mode == 'manual' else 'default',
        stored_value=effective['service_level'], pqr=classes['output_grade'], abc=classes['abc_consumption'], xyz=xyz)
    effective['service_level'] = service['effective_value']
    effective['service_level_resolution'] = service
    context = prepare_analysis(material, md, MOVEMENTS[ident], stored, require_parameters=True)
    assert context.available
    effective.pop('completeness_reference', None)
    partial = effective['lead_time_days'] is None or effective['selected_scenario'] is None
    result = calculate_approved(context.movements, period_start=START, as_of=END,
        opening_stock=md.initial_stock, official_stock=md.final_stock, declared_average_price=md.average_price,
        physical_only=partial, **effective)
    used = {'period_start': START, 'as_of': END, 'opening_stock': md.initial_stock, 'official_stock': md.final_stock,
            'declared_average_price': md.average_price, **effective}
    result['analysis_context'] = context.metadata(used, overrides=requested)
    result['classifications'] = classes
    deps = {'master_data': fields(md, MASTER_FIELDS), 'movements': [fields(m, MOVEMENT_FIELDS) for m in MOVEMENTS[ident]],
            'identity': context.identity, 'parameters': context.parameters, 'rules': {'cohort': classes['cohort_version']}}
    read = Row(result=result, identity=context.identity, dependencies=deps, contract_version=SERVICE_CONTRACT_VERSION)
    temporal = build_temporal(read)
    series = [Decimal(day['outputs']) for day in temporal['daily'] if day['outputs'] is not None]
    ready = result['service_factor'] is not None
    lt, review = effective['lead_time_days'], effective['review_period_days']
    ns = Decimal(str(service['effective_value'])) if service['effective_value'] is not None else None
    quantiles = {'lead': window_quantile(series, lt, ns) if ready else None,
                 'review': window_quantile(series, review, ns) if ready and review is not None else None}
    memory = {'quantile_lt': float(quantiles['lead']) if quantiles['lead'] is not None else None,
              'quantile_review': float(quantiles['review']) if quantiles['review'] is not None else None,
              'windows_lt': max(0, len(series)-lt+1) if lt is not None else None,
              'windows_review': max(0, len(series)-review+1) if review is not None else None,
              'positive_output_days': sum(value > 0 for value in series),
              'horizon_days': lt+review if lt is not None and review is not None else None}
    return {'raw': result, 'fields': project_fields(result), 'temporal': temporal, 'service': service,
            'used': used, 'memory': memory, 'read': read}


def politica(d):
    return tuple(d['raw'][k] for k in ('safety_stock', 'reorder_point', 'maximum_stock'))
