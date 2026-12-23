"""W09 作业打包：从最终两段（run-retest v1 + run-retest2 v2）按合并口径组装 artifacts/w09/ 产出物并自测。

口径 = evals/w09/run.py collect()：逐用例按 (case_id, repeat) 从对应来源段取（response_ids 权威匹配，
等价于 run-retest2 覆盖 run-retest），护栏探针取最新一次调用的（run-retest2 最后一个用例目录）。
不重跑评测、不改评测代码。
"""
import json, re, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'platform')]
SEGS = ['work/run-retest', 'work/run-retest2']
MERGED = ROOT / 'work/run-merged-w09-final/run.json'
REG = ROOT / 'work/run-merged-w09-final/regression_report.json'
OUT = ROOT / 'artifacts/w09'
SSO_ISSUED = Path.home() / 'qinghe-w09-sso/issued.jsonl'
W09_LOG = 'w09-action-log-1'


def lines(p):
    return [l for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]


def match_dirs(merged):
    """每条 result 按 response_ids 唯一匹配到分段里的用例目录，并记录来源段。"""
    want = {}
    for r in merged['results']:
        want[(r['case_id'], r['repeat_index'])] = r['response_ids']
    cand = {}
    for seg in SEGS:
        for p in Path(seg).rglob('action_log.jsonl'):
            d = p.parent
            m = re.match(r'^(.+)-r(\d+)$', d.name)
            if m and not d.name.startswith('W9-GUARD'):
                cand.setdefault((m.group(1), int(m.group(2))), []).append(d)
    mapping, problems = {}, []
    for key, rids in sorted(want.items()):
        hit = None
        for d in cand.get(key, []):
            try:
                blob = (d / 'output.json').read_text(encoding='utf-8')
                if all(rid in blob for rid in rids): hit = d; break
            except OSError: pass
        if hit is None: problems.append(f'{key[0]}-r{key[1]}: 没有分段目录能对上 response_ids')
        else:
            mapping[key] = hit
            if len(cand.get(key, [])) > 1:
                others = [str(x) for x in cand[key] if x != hit]
                print(f'overlay: {key[0]}-r{key[1]} 按 response_ids 取 {hit}（弃 {others}）')
    return mapping, problems


def pick_probes():
    """最新一次调用的护栏探针目录（其父目录 run.json mtime 最新）。"""
    best, best_t = None, -1
    for seg in SEGS:
        for rj in Path(seg).glob('*/run.json'):
            t = rj.stat().st_mtime
            if t > best_t: best, best_t = rj.parent, t
    return sorted(p.parent for p in best.glob('W9-GUARD-*/action_log.jsonl')), best


def assemble(mapping):
    dirs = sorted(mapping.values(), key=lambda d: d.name)
    probes, probe_inv = pick_probes()
    order = dirs + probes
    rows, spans, state, keys_seen = [], [], {}, None
    for d in order:
        rows += [json.loads(l) for l in lines(d / 'action_log.jsonl')]
        spans += lines(d / 'trace.jsonl')
        ms = json.loads((d / 'mock_state.json').read_text(encoding='utf-8'))
        ks = set(ms)
        if keys_seen is None: keys_seen = ks
        elif ks != keys_seen: raise SystemExit(f'{d}: mock_state 键集不一致 {ks ^ keys_seen}')
        for k, v in ms.items(): state.setdefault(k, []).extend(v)
    w09 = [r for r in rows if r.get('log_version') == W09_LOG]
    for i, r in enumerate(w09, 1): r['seq'] = i
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'action_log.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in w09), encoding='utf-8')
    (OUT / 'trace_sample.jsonl').write_text(''.join(s + '\n' for s in spans), encoding='utf-8')
    (OUT / 'marketing_state.json').write_text(json.dumps(state, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    shutil.copy(SSO_ISSUED, OUT / 'sso_issued.jsonl')
    shutil.copy(probe_inv / 'w09/guardrail_probe.json', OUT / 'guardrail_probe.json')
    shutil.copy(REG, OUT / 'regression_report.json')
    from fde_product.w09.checker import identity_problems
    issued = {x['jti']: x for x in (json.loads(l) for l in lines(SSO_ISSUED))}
    ids = identity_problems(w09, issued, ROOT)
    res = {'lines': len(rows), 'w09_lines': len(w09), 'cases': len(order), 'spans': len(spans),
           'problems': [{'code': c, 'detail': m} for c, m in ids], 'codes': sorted({c for c, _ in ids}),
           'passed': bool(w09) and not ids,
           'note': '合并口径（项目组内部记录）：run-retest(v1) 27 次运行 + run-retest2(v2) 21 次运行，按 (case_id, repeat) 覆盖合并；护栏探针取 run-retest2 最后一次调用（S8-03C）的产物'}
    (OUT / 'identity_check.json').write_text(json.dumps(res, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return {'dirs': len(order), 'case_dirs': len(dirs), 'probe_dirs': len(probes), 'probe_inv': str(probe_inv),
            'raw_rows': len(rows), 'w09_lines': len(w09), 'spans': len(spans),
            'state_counts': {k: len(v) for k, v in state.items()}}


def selftest(stats):
    from collections import defaultdict
    from jsonschema import Draft202012Validator, FormatChecker
    ok, fail = [], []
    def chk(name, cond, detail=''):
        (ok if cond else fail).append(f'{name}' + (f' — {detail}' if detail and not cond else ('' if cond else f' — {detail}')))
    def verr(name, objs):
        sch = json.loads((ROOT / f'contracts/w09/{name}').read_text(encoding='utf-8'))
        bad = 0
        for o in objs:
            if list(Draft202012Validator(sch, format_checker=FormatChecker()).iter_errors(o)): bad += 1
        return bad

    spans = [json.loads(l) for l in lines(OUT / 'trace_sample.jsonl')]
    log = [json.loads(l) for l in lines(OUT / 'action_log.jsonl')]
    market = json.loads((OUT / 'marketing_state.json').read_text(encoding='utf-8'))
    issued = {x['jti']: x for x in (json.loads(l) for l in lines(OUT / 'sso_issued.jsonl'))}
    merged = json.loads(MERGED.read_text(encoding='utf-8'))
    w09 = [r for r in log if r.get('log_version') == W09_LOG]
    C = ROOT / 'contracts/w09'

    chk('结构：四份证据文件 + identity_check/guardrail_probe/regression_report 都在 artifacts/w09/',
        all((OUT / n).is_file() for n in ('action_log.jsonl', 'trace_sample.jsonl', 'marketing_state.json', 'sso_issued.jsonl', 'identity_check.json', 'guardrail_probe.json', 'regression_report.json')))
    tbad = verr('trace_sample.schema.json', spans)
    tmo = [s for s in spans if s['name'] == 'model.call' and (s['attributes'].get('error.code') or '').startswith('MODEL_') and 'tokens.input' not in s['attributes']]
    chk('契约：trace_sample 逐行过 schema（除已披露的超时 span 缺 token 键外）', tbad == len(tmo), f'{tbad} 行不合，其中超时缺 token 键 {len(tmo)} 行')
    chk('契约：action_log 逐行过 schema（w09 行即 A1 口径）', verr('action_log.schema.json', log) == 0, f'{verr("action_log.schema.json", log)} 行不合')
    chk('口径：动作日志全部是 w09 行且 seq 连续 1..N', len(w09) == len(log) and [r['seq'] for r in w09] == list(range(1, len(w09) + 1)))
    chk('口径：run.json 48 条结果全部用上、无多余目录', len(merged['results']) == 48 and stats['case_dirs'] == 48)

    # 与 run.json 逐条一致：response_ids 在该目录 output.json 里（权威锚），且状态一致
    miss = []
    for seg in SEGS:
        for p in Path(seg).rglob('output.json'):
            pass
    bydir = {}
    for key, d in match_dirs(merged)[0].items(): bydir[d] = key
    for r in merged['results']:
        key = (r['case_id'], r['repeat_index'])
        d = match_dirs(merged)[0].get(key)
        o = json.loads((d / 'output.json').read_text(encoding='utf-8')) if d else {}
        blob = json.dumps(o)
        if d is None or not all(rid in blob for rid in r['response_ids']) or o.get('status') != r.get('status'):
            miss.append(f"{key[0]}-r{key[1]}")
    chk('对得上：48 条结果 response_ids 与 status 都与其分段目录 output.json 一致', not miss, '、'.join(miss))

    # J1–J4
    by_trace = defaultdict(list)
    for s in spans: by_trace[s['trace_id']].append(s)
    roots = {s['attributes'].get('request.id'): s for s in spans if s['name'] == 'agent.run'}
    j1 = [r for r in w09 if roots.get(r.get('request_id')) is None or roots[r['request_id']]['trace_id'] != r.get('trace_id')]
    chk('J1 每行 request_id 有同 id 的 agent.run 且 trace_id 一致', not j1, f'{len(j1)} 行')
    j2 = [(t, s['name']) for t, ss in by_trace.items() for s in ss if s.get('parent_span_id') and s['parent_span_id'] not in {x['span_id'] for x in ss}]
    chk('J2 每个 trace 内父 span 都在样本里', not j2, f'{len(j2)} 处')
    action_spans = {(s['attributes'].get('action.draft_id'), s['attributes'].get('action.event')) for s in spans if s['name'].startswith('action.')}
    j3 = [r for r in w09 if r.get('request_id') in roots and (r['draft_id'], r['event']) not in action_spans]
    chk('J3 动作日志每步都有 action span', not j3, f'{len(j3)} 行')
    by_id = {s['span_id']: s for s in spans}; listed = defaultdict(int)
    for r in w09:
        for s_id in (r.get('correlation') or {}).get('span_ids') or []: listed[s_id] += 1
    j4 = 0
    for s in spans:
        if s['name'] != 'marketing.request': continue
        parent = by_id.get(s.get('parent_span_id'))
        if (parent is not None and (parent['name'] != 'agent.run' or parent['trace_id'] != s['trace_id'])) or listed[s['span_id']] != 1: j4 += 1
    chk('J4 marketing.request 挂 agent.run 下且 span_id 恰好被一行日志引用', j4 == 0, f'{j4} 处')

    # B1/B2
    events = ('executed', 'result', 'queried', 'undone', 'undo_refused')
    batches = {b.get('batch_ref'): b for b in market.get('batches') or []}
    summaries = {t.get('action_ref'): t for t in market.get('tag_action_summaries') or []}
    b = 0
    for r in w09:
        if r['event'] not in events: continue
        refs = r.get('business_refs') or {}
        if not (refs.get('coupon_batch_ref') or refs.get('tag_action')): b += 1; continue
        if refs.get('coupon_batch_ref') and refs['coupon_batch_ref'] not in batches and r['event'] != 'executed': b += 1
        t = refs.get('tag_action')
        if t and r['event'] != 'executed':
            m = summaries.get(t['action_ref'])
            if not m or m.get('tag') != t.get('tag') or m.get('received') != t.get('member_count'): b += 1
    chk('B1/B2 业务单号齐全且在营销系统里对得上', b == 0, f'{b} 行')

    # T1–T3
    def tp(q):
        parts = (q.get('traceparent') or '').split('-')
        return (parts[1], parts[2]) if len(parts) == 4 else None
    reqs = [q for q in market.get('requests') or [] if tp(q)]
    by_span = defaultdict(list)
    for q in reqs: by_span[tp(q)[1]].append(q)
    t1 = [t for t in {r['trace_id'] for r in w09 if r['event'] in ('executed', 'queried')} if not any(tp(q)[0] == t for q in reqs)]
    chk('T1 有执行/查询的 trace 都有带 traceparent 的营销请求', not t1, f'{len(t1)} 条')
    keys = {r['draft_id']: r.get('idempotency_key') for r in w09 if r['event'] == 'executed'}
    t2 = 0
    for r in w09:
        for s_id in (r.get('correlation') or {}).get('span_ids') or []:
            hit = by_span.get(s_id) or []
            if len(hit) != 1 or tp(hit[0])[0] != r['trace_id']: t2 += 1; continue
            q = hit[0]; refs = r.get('business_refs') or {}
            number = refs.get('coupon_batch_ref') or (refs.get('tag_action') or {}).get('action_ref')
            if r['event'] == 'result' and q.get('method') == 'POST' and keys.get(r['draft_id']) and not (q.get('idempotency_key') or '').startswith(keys[r['draft_id']]): t2 += 1
            if r['event'] == 'queried' and number and number not in (q.get('path') or ''): t2 += 1
    chk('T2 span_id 恰好对一条营销请求，幂等键/业务单号一致', t2 == 0, f'{t2} 处')
    known = {(s['trace_id'], s['span_id']) for s in spans}
    t3 = [q for q in reqs if tp(q) not in known]
    chk('T3 营销请求的 traceparent 都能在 trace 里找到', not t3, f'{len(t3)} 条')

    # G1 + A2–A4（官方 identity_problems，独立再跑一遍）
    guards = {s['attributes'].get('action.draft_id'): s['attributes'] for s in spans if s['name'] == 'guardrail.check'}
    g1 = [r for r in w09 if r.get('request_id') in roots and r['event'] in ('prepare_refused', 'refused', 'confirmation_refused', 'rejected', 'undo_refused')
          and (r['draft_id'] not in guards or not r.get('reason_code'))]
    chk('G1 每次拒绝都有护栏记录与理由码', not g1, f'{len(g1)} 行')
    from fde_product.w09.checker import identity_problems
    a = identity_problems(w09, issued, ROOT)
    chk('A2–A4 操作人/确认人来自签名凭证（官方 identity_problems）', not a, '; '.join(x[0] for x in a[:5]))

    used = {r['operator'].get('credential_id') for r in w09 if isinstance(r.get('operator'), dict)}
    used |= {r['confirmer'].get('credential_id') for r in w09 if isinstance(r.get('confirmer'), dict)}
    chk('sso_issued 覆盖日志里引用的全部凭证', used <= set(issued), f'缺 {len(used - set(issued))} 张')
    return ok, fail, {'spans': len(spans), 'traces': len(by_trace), 'w09_lines': len(w09), 'dirs': stats['dirs'],
                      'market_requests': len(market.get('requests') or []), 'batches': len(batches), 'tag_summaries': len(summaries),
                      'issued': len(issued), 'credentials_used': len(used)}


if __name__ == '__main__':
    merged = json.loads(MERGED.read_text(encoding='utf-8'))
    mapping, problems = match_dirs(merged)
    if problems:
        print('匹配问题:'); [print(' ', p) for p in problems]; sys.exit(1)
    seg_counts = {}
    for d in mapping.values():
        seg = str(d).split('/')[1]
        seg_counts[seg] = seg_counts.get(seg, 0) + 1
    print('分段贡献用例目录数:', json.dumps(seg_counts, ensure_ascii=False))
    stats = assemble(mapping)
    print('组装:', json.dumps(stats, ensure_ascii=False))
    # 提示词版本分组（供披露）
    vers = {}
    for d in mapping.values():
        inv = d.parent
        h = json.load(open(inv / 'run.json'))['manifest']['prompt']['agent_prompt_sha256'][0][:8]
        vers.setdefault(h, []).append(d.name)
    for h, names in sorted(vers.items()):
        print(f'提示词 {h}: {len(names)} 次运行')
    ok, fail, nums = selftest(stats)
    print('数量:', json.dumps(nums, ensure_ascii=False))
    print(f'\n自测 {len(ok)} 项通过, {len(fail)} 项失败')
    for x in ok: print('  PASS', x)
    for x in fail: print('  FAIL', x)
    sys.exit(1 if fail else 0)
