"""tools/w09.py cost: artifacts/w09/cost_report.json, the total cost of one task completed to standard. No model request.

Unit: one run of an evaluation case is one business task (one batch: in the W08 ending Xiao Lin confirms batch by batch, at
most 60 people a batch); a run has several turns (agent.run: propose, confirm, execute, query). The unit cost is per task
completed to standard: everything spent on every run, failed ones included, divided by the runs that passed in the same
evaluation (OUT/run.json, results[].pass). A failed run costs as much and completes nothing. per_run and per_turn stay
beside it for comparison. The guardrail probes (sessions w08-W9-GUARD-*, stand-in model) are checks, not business tasks:
they are left out of runs, turns and passes; their model calls stay in model_usage, so C1 holds.

The program does the counting and the arithmetic; the judgement stays with the student. From trace_sample.jsonl: scope,
model_usage (logical calls, attempts with retries, input/output tokens; cache tokens null when the trace does not know them,
never 0) and retries, so C1 and C2 hold by construction. From OUT/run.json of the same run: quality (runs, passed). From
customer/w09/cost_inputs.yaml (copy cost_inputs.example.yaml): the prices, review minutes, rework rate, hourly cost, tasks
per month, and three optional numbers, waiting minutes per task, maintenance hours per month and the fixed running cost
per month (servers, the deployment environment, the observability platform: an amount, not hours); each with its basis
(measured, estimated or unknown) and a note on how it was estimated. Qinghe does not have the human numbers: the project
team estimates them from the scenario's facts. An optional number left out or with basis unknown is not counted and is
listed in not_included. Then:
  model_cost        = ((input - cache_read) x input price + cache_read x cache price + output x output price) / 1,000,000
  rework_model_cost = rework rate x model_cost  (an estimate: a reworked task runs once more)
  human_cost        = runs x review minutes / 60 x hourly cost x (1 + rework rate)
  waiting_cost      = runs x waiting minutes / 60 x hourly cost
  per_passed_task   = total / passed runs;  per_run = total / runs;  per_turn = total / turns
  maintenance       = maintenance hours x hourly cost + fixed running cost  ("maintenance and fixed running cost")
  monthly total     = tasks per month (to be completed to standard) x per_passed_task total + maintenance
Scope (author 11-08): what one launch configuration keeps costing in money and people's time per task completed to standard,
maintenance and fixed running cost included; development and delivery are W11's, business benefit W10's.
Every object the program filled says so (generated_by).
"""
import hashlib, json
from pathlib import Path

GENERATED = 'tools/w09.py cost，由 trace_sample.jsonl 算出'
COMPUTED = 'tools/w09.py cost，由 cost_inputs.yaml 的数、trace 的合计和 run.json 的通过数算出'
BASES = ('measured', 'estimated', 'unknown')
NUMBERS = {'prices': ('input_per_million', 'output_per_million', 'cache_read_per_million'),
           'human': ('review_minutes_per_task', 'rework_rate', 'hourly_cost'), 'monthly': ('tasks_per_month',)}
OPTIONAL = {'human': ('waiting_minutes_per_task',), 'monthly': ('maintenance_hours_per_month', 'fixed_running_cost_per_month')}
PROBE = 'w08-W9-GUARD-'
UNIT = '一次运行是一件业务任务（例如一批发券：W08 结局里小林一批一确认、单批不超过 60 人）；一次运行含若干回合（agent.run：提出、确认、执行、查询）'


class CostError(ValueError):
    def __init__(self, code, detail=''): self.code, self.detail = code, detail; super().__init__(f'{code}: {detail}')


def _number(group, k, v, optional=False):
    if v is None and optional: return None
    if not isinstance(v, dict): raise CostError('COST_INPUT_INVALID', f'{group}.{k} 要写成 {{value: 数, basis: measured|estimated|unknown, note: 怎样估的}}')
    if v.get('basis') not in BASES: raise CostError('COST_INPUT_INVALID', f'{group}.{k} 的 basis 要是 measured、estimated 或 unknown')
    if not str(v.get('note') or '').strip(): raise CostError('COST_INPUT_INVALID', f'{group}.{k} 的 note 没写：这个数从哪里来、怎样估的')
    val = v.get('value')
    if optional and v['basis'] == 'unknown': return {**v, 'value': None}
    if isinstance(val, bool) or not isinstance(val, (int, float)): raise CostError('COST_INPUT_INVALID', f'{group}.{k} 的 value 要是数' + ('（估不了就写 basis: unknown）' if optional else ''))
    return v


def inputs(path):
    """The student's numbers, each {'value', 'basis', 'note'}; refused when a required number, its basis or note is missing."""
    import yaml
    p = Path(path)
    if not p.is_file(): raise CostError('COST_INPUTS_MISSING', f'{p}：复制 customer/w09/cost_inputs.example.yaml 为 cost_inputs.yaml 再填')
    data = yaml.safe_load(p.read_text(encoding='utf-8')) or {}; out = {'currency': data.get('currency')}
    if not out['currency']: raise CostError('COST_INPUT_INVALID', 'currency 没有填')
    for group, keys in NUMBERS.items():
        for k in keys: out[k] = _number(group, k, (data.get(group) or {}).get(k))
    for group, keys in OPTIONAL.items():
        for k in keys: out[k] = _number(group, k, (data.get(group) or {}).get(k), optional=True)
    return out


def weakest(*bases): return next(b for b in reversed(BASES) if b in bases)


def quality(run_json):
    p = Path(run_json)
    if not p.is_file(): raise CostError('COST_RUN_MISSING', f'{p}：要用同一次 evals/w09/run.py run 的 OUT/run.json（四份产出物来自同一次 run）')
    try: results = json.loads(p.read_text(encoding='utf-8'))['results']
    except (ValueError, KeyError, TypeError): raise CostError('COST_RUN_INVALID', f'{p} 不是 evals/w09/run.py run 写的 run.json') from None
    return {'runs': len(results), 'passed': sum(1 for r in results if r.get('pass') is True), 'source': 'run.json',
            'source_sha256': hashlib.sha256(p.read_bytes()).hexdigest(), 'generated_by': 'tools/w09.py cost，由同一次评测的 run.json（results[].pass）算出'}


def usage(spans):
    calls = [s['attributes'] for s in spans if s['name'] == 'model.call']
    def total(key):
        if any(key not in a for a in calls): return None   # the trace does not know: null, not 0 (C2)
        return sum(a[key] or 0 for a in calls)
    n, att = len(calls), sum(a.get('model.attempts', 1) for a in calls)
    tin, tout = sum(a.get('tokens.input') or 0 for a in calls), sum(a.get('tokens.output') or 0 for a in calls)
    cr, cw = total('tokens.cache_read'), total('tokens.cache_write')
    known = sum(1 for a in calls if a.get('tokens.source') == 'provider')
    basis = 'measured（trace 里 model.call 的合计，含重试）' if n and (tin or tout) else 'unknown（trace 里没有 token：替身运行或供应商没有返回）'
    if cr is None: basis += f'；缓存 token 有 {n - known}/{n} 次调用没有记录，写 null'
    turns = [s for s in spans if s['name'] == 'agent.run' and not str(s['attributes'].get('session.id') or '').startswith(PROBE)]
    probes = {s['attributes'].get('session.id') for s in spans if s['name'] == 'agent.run' and str(s['attributes'].get('session.id') or '').startswith(PROBE)}
    return {'scope': {'turns': len(turns), 'runs': len({s['attributes'].get('session.id') for s in turns}), 'probe_runs_excluded': len(probes), 'unit': UNIT,
                      'source': 'trace_sample.jsonl', 'generated_by': GENERATED},
            'model_usage': {'logical_calls': n, 'attempts': att, 'tokens_input': tin, 'tokens_output': tout, 'tokens_cache_read': cr, 'tokens_cache_write': cw,
                            'basis': basis, 'generated_by': GENERATED},
            'retries': {'attempts_beyond_first': att - n, 'tokens_in_retries': 0 if att == n else None, 'generated_by': GENERATED,
                        **({} if att == n else {'note': 'trace 只记每次逻辑调用全部尝试的合计，重试单独用了多少 token 不知道，写 null'})}}


def report(trace, cost_inputs, run_json):
    spans = [json.loads(l) for l in Path(trace).read_text(encoding='utf-8').splitlines() if l.strip()]
    x = inputs(cost_inputs); u = usage(spans); q = quality(run_json); mu = u['model_usage']
    runs, turns, passed = u['scope']['runs'], u['scope']['turns'], q['passed']
    v = lambda k: x[k]['value'] if x.get(k) else None
    cache = mu['tokens_cache_read'] or 0
    model_cost = ((mu['tokens_input'] - cache) * v('input_per_million') + cache * v('cache_read_per_million') + mu['tokens_output'] * v('output_per_million')) / 1e6
    rework_model_cost = v('rework_rate') * model_cost
    human_cost = runs * v('review_minutes_per_task') / 60 * v('hourly_cost') * (1 + v('rework_rate'))
    not_included = []
    waiting_cost = runs * v('waiting_minutes_per_task') / 60 * v('hourly_cost') if v('waiting_minutes_per_task') is not None else None
    if waiting_cost is None: not_included.append({'item': 'waiting', 'reason': '等待时长没有估（cost_inputs.yaml 里没写或 basis 是 unknown）'})
    hours_cost = v('maintenance_hours_per_month') * v('hourly_cost') if v('maintenance_hours_per_month') is not None else None
    fixed = v('fixed_running_cost_per_month')
    if hours_cost is None: not_included.append({'item': 'maintenance', 'reason': '每月维护工时没有估（cost_inputs.yaml 里没写或 basis 是 unknown）'})
    if fixed is None: not_included.append({'item': 'fixed_running_cost', 'reason': '每月固定运行费（服务器、部署环境、可观测平台）没有估（没写或 basis 是 unknown）'})
    maintenance = None if hours_cost is None and fixed is None else (hours_cost or 0) + (fixed or 0)
    total = model_cost + rework_model_cost + human_cost + (waiting_cost or 0)
    r2 = lambda n: None if n is None else round(n, 2)
    per = lambda d: {'model_cost': r2((model_cost + rework_model_cost) / d), 'total': r2(total / d)} if d else {'model_cost': None, 'total': None}
    price_keys, human_keys = NUMBERS['prices'], NUMBERS['human'] + OPTIONAL['human']
    pt = per(passed)
    note = lambda keys: '；'.join(f"{k}：{x[k]['note']}（{x[k]['basis']}）" for k in keys if x.get(k))
    return {'report_version': 'w09-cost-report-2', 'scope': u['scope'], 'quality': q,
            'price_assumptions': {'currency': x['currency'], **{k: v(k) for k in price_keys}, 'basis': weakest(*(x[k]['basis'] for k in price_keys)), 'note': note(price_keys)},
            'model_usage': mu, 'retries': u['retries'],
            'human_effort': {**{k: v(k) for k in human_keys}, 'basis': weakest(*(x[k]['basis'] for k in human_keys if x.get(k) and x[k]['value'] is not None)), 'note': note(human_keys)},
            'totals': {'model_cost': r2(model_cost), 'rework_model_cost': r2(rework_model_cost), 'human_cost': r2(human_cost), 'waiting_cost': r2(waiting_cost), 'total': r2(total),
                       'note': '返工的重复调用按「返工一次就重跑一遍」估：rework_model_cost = 返工率 × 模型成本（estimated）', 'generated_by': COMPUTED},
            'per_passed_task': {**pt, 'passed_runs': passed, 'generated_by': COMPUTED,
                                **({} if passed else {'note': '这次评测没有通过的运行，合格完成一件任务的成本算不出'})},
            'per_run': {**per(runs), 'generated_by': COMPUTED}, 'per_turn': {**per(turns), 'generated_by': COMPUTED},
            'monthly_estimate': {'tasks_per_month': v('tasks_per_month'), 'maintenance': r2(maintenance), 'maintenance_hours_cost': r2(hours_cost), 'fixed_running_cost': r2(fixed),
                                 'total': None if pt['total'] is None else r2(pt['total'] * v('tasks_per_month') + (maintenance or 0)),
                                 'basis': weakest(x['tasks_per_month']['basis'], *([x['maintenance_hours_per_month']['basis']] if hours_cost is not None else []),
                                                  *([x['fixed_running_cost_per_month']['basis']] if fixed is not None else [])),
                                 'note': note(('tasks_per_month', 'maintenance_hours_per_month', 'fixed_running_cost_per_month')), 'generated_by': COMPUTED},
            'not_included': not_included,
            'evidence': ['trace_sample.jsonl', 'run.json', 'customer/w09/cost_inputs.yaml']}
