"""I05 read projection of qualified P1/V3 inputs; no policy reanalysis by month.

Canonical decimal strings retain exact physical identities. The existing V3
motor owns period statistics, opening selection and policy. No DB writes live
here; current-source reconstruction is not historical replay.
"""
from calendar import monthrange
from collections import defaultdict
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from . import lineage

VERSION = 'agro-mro-approved-temporal-1.0.0'
POLICY_REASON = 'historical_policy_contract_or_parameters_unavailable'
LABELS = {'entries':'Entradas registradas','outputs':'Saídas registradas','stock':'Saldo reconstruído',
          'official_stock':'Saldo oficial documentado','average_consumption':'Consumo médio histórico',
          'average_price':'Preço histórico','stock_value':'Valor histórico','turnover':'Giro histórico',
          'coverage':'Cobertura histórica','safety_stock':'Estoque de segurança histórico',
          'reorder_point':'Ponto de pedido histórico','maximum_stock':'Estoque máximo histórico'}


def decimal(value):
    if value is None:return None
    result=Decimal(str(value))
    if not result.is_finite():raise ValueError('Non-finite temporal input')
    return result


def amount(value):
    return None if value is None else format(value if value else Decimal(0),'f')


def build_temporal(read, *, visual_start=None, visual_end=None, months=None):
    """Project one detached approved read; filter only after full daily trajectory."""
    r=read.result;ctx=r['analysis_context'];period=deepcopy(r['analysis_period'])
    start,end=date.fromisoformat(period['start']),date.fromisoformat(period['end'])
    if months is not None:
        if type(months) is not int or not 1<=months<=12:raise ValueError('Invalid visual month count')
        if visual_start is not None or visual_end is not None:raise ValueError('Choose dates or months')
        index=end.year*12+end.month-1-months+1
        visual_start=max(start,date(index//12,index%12+1,1))
    vs,ve=visual_start or start,visual_end or end
    if not isinstance(vs,date) or not isinstance(ve,date) or not start<=vs<=ve<=end:
        raise ValueError('Visual period must be inside the inclusive MD period')
    identity=deepcopy(read.identity);eligible=set(ctx['eligible_movement_ids']);chosen=[]
    for move in read.dependencies['movements']:
        if move['id'] not in eligible:continue
        day=date.fromisoformat(move['occurred_on']);q=decimal(move['quantity'])
        if move['workspace_id']!=identity['workspace_id'] or move['material_id']!=identity['id'] or not start<=day<=end or move['direction'] not in ('IN','OUT') or q is None or q<=0:
            raise ValueError('Temporal projection requires qualified P1 movements')
        chosen.append((move,day,q))
    if len(chosen)!=len(eligible):raise ValueError('Eligible source identity missing')
    md=read.dependencies['master_data'];declared=decimal(md['initial_stock']);official=decimal(md['final_stock'])
    incoming=sum((q for m,d,q in chosen if m['direction']=='IN'),Decimal(0))
    outgoing=sum((q for m,d,q in chosen if m['direction']=='OUT'),Decimal(0))
    # Exact representation of R02's selected opening, using the same source and
    # approved precedence. Do not round the transport float before daily sums.
    inferred=official-incoming+outgoing if official is not None else None
    opening=inferred if r['opening_origin']=='reverse_from_official_final' else declared if r['opening_origin']=='declared_opening' else None
    registered_daily=bool(chosen) or r['source_completeness']=='customer_declared_not_independently_proven'
    unavailable_reason=None if registered_daily else 'source_completeness_unproven_without_eligible_movements'
    buckets=defaultdict(lambda:{'entries':Decimal(0),'outputs':Decimal(0),'ids':[]})
    for m,day,q in chosen:
        buckets[day]['entries' if m['direction']=='IN' else 'outputs']+=q
        buckets[day]['ids'].append(m['id'])
    full=[];running=opening
    for n in range(period['days']):
        day=start+timedelta(days=n);b=buckets[day];previous=running
        if registered_daily and running is not None:running+=b['entries']-b['outputs']
        full.append({'date':day.isoformat(),'opening_stock':amount(previous) if registered_daily else None,
          'entries':amount(b['entries']) if registered_daily else None,'outputs':amount(b['outputs']) if registered_daily else None,
          'stock':amount(running) if registered_daily else None,'official_stock':amount(official) if day==end else None,
          'movement_count':len(b['ids']),'movement_ids':b['ids'],
          'observation':'registered_movements' if b['ids'] else 'no_registered_movements' if registered_daily else 'source_unavailable',
          'zero_demand_customer_declared':bool(registered_daily and not b['outputs'] and r['source_completeness']=='customer_declared_not_independently_proven'),
          'state':'available' if registered_daily and running is not None else 'partial' if registered_daily else 'unavailable',
          'reason':unavailable_reason or ('opening_reference_missing' if running is None else None)})
    selected=[p for p in full if vs.isoformat()<=p['date']<=ve.isoformat()]
    groups=defaultdict(list)
    for p in selected:groups[p['date'][:7]].append(p)
    monthly=[]
    for month,points in groups.items():
        last=points[-1];year,mon=map(int,month.split('-'));nc={key:None for key in LABELS if key not in ('entries','outputs','stock','official_stock')}
        monthly.append({'period':month,'start':points[0]['date'],'end':last['date'],'days':len(points),
          'partial_month':points[0]['date']!=month+'-01' or last['date']!=f'{month}-{monthrange(year,mon)[1]:02}',
          'opening_stock':points[0]['opening_stock'],'stock':last['stock'],
          'entries':amount(sum((decimal(p['entries']) for p in points),Decimal(0))) if registered_daily else None,
          'outputs':amount(sum((decimal(p['outputs']) for p in points),Decimal(0))) if registered_daily else None,
          'official_stock':amount(official) if last['date']==end.isoformat() else None,
          'official_date':end.isoformat() if official is not None and last['date']==end.isoformat() else None,
          'official_source':'master_official_final' if official is not None and last['date']==end.isoformat() else None,
          'state':last['state'],'status':last['state'],'reason':last['reason'],**nc,
          'indicator_reasons':{key:POLICY_REASON if key in ('safety_stock','reorder_point','maximum_stock','coverage') else 'historical_metric_contract_unavailable' for key in nc}})
    derived_declared=declared+incoming-outgoing if declared is not None else None
    warnings=[]
    if r['source_completeness']=='not_proven':warnings.append('Completude não comprovada: dias sem registros não comprovam demanda zero.')
    if opening is None:warnings.append('Sem abertura qualificada: fluxos registrados podem ser exibidos; saldos reconstruídos ficam NC.')
    if unavailable_reason:warnings.append('Sem movimentos elegíveis e sem declaração de completude: série temporal indisponível.')
    return {'identity':identity,'temporal_version':VERSION,'analysis_period':period,
      'visual_period':{'start':vs.isoformat(),'end':ve.isoformat(),'days':len(selected),'kind':'visual_filter_only'},
      'nature':'current_sources_reconstruction_not_historical_replay','status':'available' if registered_daily and opening is not None else 'partial' if registered_daily else 'unavailable',
      'reason':unavailable_reason or ('opening_reference_missing' if opening is None else None),
      'openings':{'declared':amount(declared),'inferred':amount(inferred),'used':amount(opening),'origin':r['opening_origin'],
          'declared_timing':md.get('opening_balance_timing'),'date':start.isoformat()},
      'reconciliation':{'reconstructed_from_declared':amount(derived_declared),'official_stock':amount(official),
          'official_date':end.isoformat() if official is not None else None,'official_source':r['stock_source'],
          'delta_declared_minus_official':amount(derived_declared-official) if derived_declared is not None and official is not None else None,
          'used_closing':full[-1]['stock'],'warning':'Inferred opening reconciles with official by construction; it does not validate the declared opening.'},
      'period_indicators':{key:r[key] for key in ('average_stock','turnover','stock_value','accounting_price','average_daily_consumption','incoming_quantity','outgoing_quantity')},
      'daily':selected,'rows':monthly,'months':len(monthly),'methodology':VERSION,
      'historical_metrics_state':'not_calculated_without_temporal_contract','warnings':warnings,
      'memory':{'mode':'read_only','analysis_id':None,'calculated_at':datetime.now(timezone.utc).isoformat(),
          'context_version':ctx['contract_version'],'source_version':ctx['source_version'],'mathematical_version':r['calculation_version'],
          'service_version':read.contract_version,'dependency_fingerprint':lineage.hash_value(read.dependencies),
          'dependencies':deepcopy(read.dependencies),'source_completeness':r['source_completeness'],
          'eligible_movement_ids':ctx['eligible_movement_ids'],'excluded_movements':ctx['excluded_movements'],
          'parameter_origins':deepcopy(ctx['effective_parameter_origins']),
          'effective_parameters':deepcopy(ctx['effective_parameters']),
          'explicit_read_overrides':deepcopy(ctx.get('simulation_overrides',{})),
          'completeness_reference':ctx.get('simulation_overrides',{}).get('completeness_reference'),
          'requested_by':None,'historical_replay':'separate_original_P2_only_matching_software'}}
