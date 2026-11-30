"""I03 read projection. Copies approved results; contains no inventory formulas.

Presentation state and labels are separate from the frozen V3 result. A current
read has no P2 AnalysisRun ID: only explicit P3 recording creates that evidence.
"""
from copy import deepcopy

VERSION = 'agro-mro-material-sheet-1.0.0'
METHOD_RULES = {
    'safety_stock': {'inverse_normal':'R10', 'tmea':'R11', 'root_traditional':'R12',
                     'factor_traditional':'R13', 'engine':'R14'},
    'reorder_point': {'traditional':'R15', 'engine':'R16'},
    'maximum_stock': {'traditional':'R17', 'agro_mro':'R18', 'engine':'R19',
                      'periodic_es':'R20', 'normal_fixed':'R21', 'normal_variable':'R22', 'poisson_unit':'R23'}}
MAXIMUM_IDS = {'traditional':'EM-01', 'agro_mro':'EM-02', 'engine':'EM-03',
               'periodic_es':'EM-04', 'normal_fixed':'EM-05', 'normal_variable':'EM-06', 'poisson_unit':'EM-07'}
FIELD_RULES = {
 'observation_days':'R01','stock_quantity':'R02','opening_declared':'R02','inferred_opening':'R02',
 'opening_used':'R02','reconstructed_final_from_declared':'R02','reconciliation_delta':'R02',
 'incoming_quantity':'R01','outgoing_quantity':'R01','average_stock':'R03','turnover':'R04',
 'stock_value':'R05','accounting_price':'R05','average_daily_consumption':'R06',
 'daily_demand_std_dev':'R10','lead_time_demand':'R15','maximum_daily_consumption':'R26',
 'tmea_days':'R11','service_factor':'R09','coverage_days':'R26',
 'safety_stock':'R10–R14','reorder_point':'R15–R16','maximum_selected':'R17–R19','maximum_stock':'R17–R19'}
PARAMETERS = {
 'inverse_normal':('service_level','lead_time_days'),
 'tmea':('service_level','lead_time_days','lead_time_std_dev'),
 'root_traditional':('service_level','lead_time_days','lead_time_std_dev'),
 'factor_traditional':('service_level','lead_time_days'),
 'engine':('service_level','lead_time_days'),
 'traditional':('service_level','lead_time_days'),
 'agro_mro':('service_level','lead_time_days','review_period_days','lead_time_std_dev'),
 'periodic_es':('service_level','lead_time_days','review_period_days','protection_safety_stock','protection_horizon_days','protection_reference'),
 'normal_fixed':('service_level','lead_time_days','review_period_days'),
 'normal_variable':('service_level','lead_time_days','review_period_days','lead_time_std_dev'),
 'poisson_unit':('service_level','lead_time_days','review_period_days','quantity_nature')}


def state(value, reason=None, *, conflict=False):
    return {'state':'conflict' if conflict else 'unavailable' if value is None else 'zero' if value==0 else 'available',
            'reason':reason if value is None or conflict else None}


def project_fields(r):
    """Detached scalar field projection shared by sheet and dashboard.

    Reads approved results only. No method cards or nested result copies.
    Values are immutable numbers/text; each field dictionary is newly owned.
    """
    fields={}
    for name,rule in FIELD_RULES.items():
        value=r[name]; reason=None
        if value is None:
            if name in ('stock_quantity','inferred_opening'): reason='official_stock_missing'
            elif name=='opening_declared': reason='opening_not_declared'
            elif name in ('reconstructed_final_from_declared','reconciliation_delta'): reason='reconciliation_input_missing'
            elif name in ('stock_value','accounting_price'): reason='accounting_price_or_official_stock_missing'
            elif name=='average_stock': reason='stock_reference_or_daily_source_missing'
            elif name=='turnover': reason='positive_average_stock_or_consumption_missing'
            elif name in ('coverage_days','tmea_days'): reason='positive_consumption_missing'
            elif name in ('average_daily_consumption','daily_demand_std_dev','maximum_daily_consumption'):
                reason='movements_insufficient'
            elif name=='lead_time_demand':
                reason='movements_insufficient' if r['average_daily_consumption'] is None else r['reason'] or 'required_input_missing'
            elif name in ('safety_stock','reorder_point','maximum_stock','maximum_selected'):
                reason=r['reason'] or 'selected_method_unavailable'
            else: reason=r['reason'] or 'movements_insufficient'
        source = r['selected_sources'].get(name) if name in r['selected_sources'] else (
            r['stock_source'] if name=='stock_quantity' else r['price_source'] if name in ('stock_value','accounting_price')
            else r['opening_origin'] if name in ('opening_used','inferred_opening') else 'approved_v3_result')
        fields[name]={'value':value,'rule':rule,'rule_version':r['calculation_version'],'source':source,
            **state(value,reason,conflict=name=='maximum_stock' and r['manual_conflict'])}
    return fields


def project_sheet(read, material, *, read_mode='stored_parameters'):
    r=deepcopy(read.result)
    context=r['analysis_context']; origins=context['effective_parameter_origins']
    fields=project_fields(r)
    groups={}
    for family,rows in r['calculation_methods'].items():
        all_rows=rows if family!='maximum_stock' else rows[:-1]+r['additional_maximum_methods']+rows[-1:]
        groups[family]=[]
        for original in all_rows:
            row=deepcopy(original); key=row['key']; manual=key=='client'
            names=PARAMETERS.get(key,()) if not manual else ('manual_'+family,)
            if family=='maximum_stock' and key=='engine': names+=('review_period_days',)
            parameter_context={name:deepcopy(origins[name]) for name in names if name in origins}
            row.update(rule=METHOD_RULES[family].get(key,'R24'),method_id=MAXIMUM_IDS.get(key) if family=='maximum_stock' and not manual else None,
                warning=row.get('reason') if row['value'] is not None else None,
                rule_version=row.get('rule_version',r['calculation_version']),
                **state(row['value'],row.get('reason')),
                raw_state=state(row['raw_value'],row.get('reason'))['state'],
                quantum=r['quantity_policy']['quantum'],quantity_policy=deepcopy(r['quantity_policy']),
                parameters=parameter_context,service_level_resolution=deepcopy(r['service_level_resolution']),
                statistics={k:r[k] for k in ('average_daily_consumption','daily_demand_std_dev','tmea_days','service_factor','B_days','observation_days')},
                applicability=row.get('applicability','not_evaluated'),
                selection_role='manual' if manual else 'comparison_only' if row['selection_scope']=='comparison_only' else 'automatic',
                dependencies={'safety_stock':r['safety_stock'],'reorder_point':r['reorder_point'],
                    'selected_sources':deepcopy(r['selected_sources'])})
            groups[family].append(row)
    unavailable=[name for name,v in fields.items() if v['state'] in ('unavailable','conflict')]
    thermometer_keys=('stock_quantity','safety_stock','reorder_point','maximum_stock')
    missing_limits=[k for k in thermometer_keys if fields[k]['state'] in ('unavailable','conflict')]
    md=read.dependencies['master_data']
    xyz=None if md.get('xyz_source')=='agro_mro_default' else md.get('xyz_criticality')
    purchase=None if md.get('purchasability_source')=='agro_mro_default' else md.get('purchasability')
    classification_view={'identity':deepcopy(read.identity),'classifications':deepcopy(r['classifications']),
        'service_level_resolution':deepcopy(r['service_level_resolution']),
        'declared':{'xyz':xyz,'purchasability':purchase,'customer_abc':md.get('customer_abc')},
        'effective':{'xyz':xyz if xyz is not None else 'X','xyz_source':'customer' if xyz is not None else 'agro_mro_default',
            'purchasability':purchase if purchase is not None else 3,'purchasability_source':'customer' if purchase is not None else 'agro_mro_default'},
        'warnings':(['XYZ não declarado: X efetivo'] if xyz is None else [])+(['Comprabilidade não declarada: 3 efetivo'] if purchase is None else [])}
    return {'identity':deepcopy(read.identity),'material':deepcopy(material),'contract_version':read.contract_version,
        'classification_view':classification_view,
        'presentation_version':VERSION,'indicators':r,'fields':fields,'methods':groups,
        'analysis_period':deepcopy(r['analysis_period']),
        'availability':{'state':'partial' if unavailable else 'available','unavailable_fields':unavailable},
        'thermometer':{'state':'unavailable' if fields['stock_quantity']['value'] is None else 'partial' if missing_limits else 'available',
            'missing':missing_limits,'limits':{k:deepcopy(fields[k]) for k in thermometer_keys},
            'diagnosis':'not_evaluated','reason':'managerial_diagnosis_outside_demonstrated_contract'},
        'memory':{'analysis_id':None,'mode':'read_only','read_mode':read_mode,
            'source_version':context['source_version'],'calculation_version':context['calculation_version'],
            'mathematical_version':r['calculation_version'],'service_version':read.contract_version,
            'context_version':context['contract_version'],'identity':deepcopy(read.identity),
            'effective_parameters':deepcopy(context['effective_parameters']),'parameter_origins':deepcopy(origins),
            'dependencies':deepcopy(read.dependencies),'source_completeness':r['source_completeness'],
            'statistical_applicability':r['applicability'],'historical_replay':'only_matching_software_version'}}
