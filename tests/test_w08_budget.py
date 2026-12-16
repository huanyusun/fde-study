"""预算记账测试（审计二轮要求的真实路径版本）。

不手写含 requested 的结果行：通过真实 prepare→confirm→execute（_request 打补丁模拟超时或本地 Mock 响应）
让 ActionRuntime 生成真实 action_log，再由 _used_coupon_cents 读账。覆盖：
  超时未知占额 3000（新日志形态=连接器自描述字段；旧日志形态=手删自描述字段后仍从 params 还原）、
  重复查询不重复占额、未知后核实成功、部分撤销退额、无法还原人数/面额时返回 None 且 decide 拒绝。
全程无网络、不调模型；模板 GET 用罐头响应，POST/GET 行为按用例打补丁。"""
import importlib.util
import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'platform'))
sys.path.insert(0, str(ROOT / 'evals'))
from w07.harness import fresh_home  # noqa: E402
from fde_product.w06.runtime import SecureMemberService  # noqa: E402
from fde_product.w08.runtime import ActionRuntime  # noqa: E402

FACES = {'QH-MJ-10': 10}
MEMBERS = ['U016d92c6514e0817a582f4e2', 'U058684ad316fbb99876fb197', 'U12568d6ea5043f3c53cc1047']
TEMPLATES = {'templates': [{'template_id': 'QH-MJ-10', 'name': '满减 10 元', 'face_value_cents': 1000},
                           {'template_id': 'QH-MJ-05', 'name': '满减 5 元', 'face_value_cents': 500}]}


def load_confirmation():
    spec = importlib.util.spec_from_file_location('qinghe_w08_confirmation', ROOT / 'customer/w08/confirmation.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def batch_body(ref, status='completed', issued=3):
    items = [{'member_id': m, 'status': 'issued' if i < issued else 'failed',
              'coupon_id': f'CPN-{ref}-{i}' if i < issued else None,
              'error_code': None if i < issued else 'RATE_LIMITED'} for i, m in enumerate(sorted(MEMBERS))]
    for it in items:
        if it['status'] == 'issued':
            it['coupon_status'] = 'issued'
    return {'batch_ref': ref, 'template_id': 'QH-MJ-10', 'status': status, 'requested': len(MEMBERS),
            'issued': issued, 'failed': len(MEMBERS) - issued, 'items': items}


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    """真实 ActionRuntime：夹具 limits（测试自确认，与正式配置的差异见方案技术验收缺口节）、真实 home 拷贝与真实连接器。"""
    home = fresh_home(ROOT / 'work/w08-home', ROOT / 'work')  # 兄弟目录：binding 的相对 engine_root 才成立
    (home / 'action-binding.json').write_text((ROOT / 'work/w08-home/action-binding.json').read_text())
    service = SecureMemberService(home / 'member-binding.json')
    b = json.loads((home / 'action-binding.json').read_text())
    definitions = {**json.loads((ROOT / b['definitions']).read_text(encoding='utf-8')), 'ontology_version': b['ontology_version']}
    rt = ActionRuntime(ROOT, home, service, service.policy.stamp()['ref'], definitions)
    rt.limits = yaml.safe_load((ROOT / 'work/drafts/limits.fixture.yaml').read_text(encoding='utf-8'))
    return rt


def patch_request(runtime, post_side, monkeypatch):
    """把连接器模块命名空间里的 _request 换成测试桩：GET 模板给罐头，POST 走用例行为。"""
    spec = runtime.specs['issue_coupons']
    globals_dict = spec.prepare.__globals__

    def fake_request(method, path, body=None, key=None):
        if method == 'GET' and 'coupon-templates' in path:
            return 200, TEMPLATES, {}
        if method == 'GET' and 'coupon-batches/' in path:
            return 200, batch_body(path.rstrip('/').rsplit('/', 1)[-1]), {}
        return post_side(method, path, body if isinstance(body, dict) else {}, key or 'k-test')
    monkeypatch.setitem(globals_dict, '_request', fake_request)
    return globals_dict


def propose_and_confirm(runtime, members=MEMBERS):
    who = runtime.member_service.identity('hq-ops-01')
    tool, draft = runtime.propose('issue_coupons', {'template_id': 'QH-MJ-10', 'member_ids': members}, who, 't-budget')
    assert tool.get('status') == 'ok', tool
    by = runtime.member_service.identity('hq-ops-01')
    runtime.confirm(draft['id'], draft['session'], draft['hash'], True, {'account_id': by['account_id'], 'role': by.get('role')})
    return draft


def used_cents(home):
    return load_confirmation()._used_coupon_cents({'home': str(home)}, FACES)


def test_timeout_unknown_occupies_3000(runtime, tmp_path, monkeypatch):
    """真实超时分支（POST→None）：runtime 落真实日志（新形态含自描述字段），预算读出 3000 分。"""
    patch_request(runtime, lambda m, p, b, k: (None, {}, {}), monkeypatch)
    draft = propose_and_confirm(runtime)
    result = runtime.execute(draft['id'])
    assert result['status'] == 'unknown'
    logged = [json.loads(l) for l in (Path(runtime.home) / 'action_log.jsonl').read_text().splitlines()]
    result_row = next(r for r in logged if r['event'] == 'result')
    assert result_row['result']['outcome'] == 'unknown'
    assert used_cents(runtime.home) == 3 * 10 * 100


def test_timeout_old_log_shape_still_reads_params(runtime, tmp_path, monkeypatch):
    """旧日志形态：把结果行的自描述字段删掉（模拟旧连接器产物），预算从不可变 params 还原 3000 分。"""
    patch_request(runtime, lambda m, p, b, k: (None, {}, {}), monkeypatch)
    draft = propose_and_confirm(runtime)
    runtime.execute(draft['id'])
    log = Path(runtime.home) / 'action_log.jsonl'
    rows = [json.loads(l) for l in log.read_text().splitlines()]
    for r in rows:
        if r['event'] == 'result':
            for k in ('template_id', 'face_value_cents', 'requested', 'issued', 'failed'):
                r['result'].pop(k, None)
    log.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')
    assert used_cents(runtime.home) == 3 * 10 * 100


def test_query_after_unknown_counts_once(runtime, tmp_path, monkeypatch):
    """重复查询不重复占额：超时后查询核实成功，预算仍是 3000（不是 6000）。"""
    state = {'calls': 0}

    def post_side(m, p, b, k):
        state['calls'] += 1
        if state['calls'] == 1:
            return None, {}, {}  # execute 超时
        return 200, batch_body(b['batch_ref']), {}  # 查询核实成功
    patch_request(runtime, post_side, monkeypatch)
    draft = propose_and_confirm(runtime)
    runtime.execute(draft['id'])
    runtime.query(draft['id'])
    assert used_cents(runtime.home) == 3 * 10 * 100


def test_unknown_then_undo_refund(runtime, tmp_path):
    """部分撤销退额（全部走真实本地 Mock）：发 3 张，核销 1 张，撤销 2 张，预算剩 1000 分。"""
    from fde_product.w08.marketing_mock import make_server
    import threading, os
    server = make_server(tmp_path / 'marketing.sqlite', 0, None)
    os.environ['FDE_W08_MARKETING_URL'] = f'http://127.0.0.1:{server.server_address[1]}'
    os.environ['FDE_W08_MARKETING_TOKEN'] = 'qinghe-tech-demo-token'
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        draft = propose_and_confirm(runtime)
        result = runtime.execute(draft['id'])
        assert result['status'] == 'applied', result
        st = server.store.state()
        assert st['coupons'], '真实 Mock 上应当有 3 张券'
        server.store.redeem(st['coupons'][0]['coupon_id'])
        out = runtime.undo(draft['id'], {'account_id': 'hq-ops-01', 'role': 'hq_member_ops'})
        assert out['undo']['outcome'] == 'partial'
        assert len(out['undo']['revoked']) == 2
        budget_seen = used_cents(runtime.home)
        Path('/tmp/w08_undo_log_tail.txt').write_text(
            '\n'.join((Path(runtime.home) / 'action_log.jsonl').read_text().splitlines()[-4:]), encoding='utf-8')
        assert budget_seen == 1 * 10 * 100
    finally:
        server.shutdown()
        os.environ.pop('FDE_W08_MARKETING_URL', None)


def test_unrecoverable_log_returns_none_and_decide_denies(runtime, tmp_path, monkeypatch):
    """人数与面额都无法还原（params 与结果字段全缺）→ 返回 None，decide 拒绝后续发券。"""
    patch_request(runtime, lambda m, p, b, k: (200, batch_body(b['batch_ref']), {}), monkeypatch)
    draft = propose_and_confirm(runtime)
    runtime.execute(draft['id'])
    log = Path(runtime.home) / 'action_log.jsonl'
    rows = [json.loads(l) for l in log.read_text().splitlines()]
    for r in rows:
        if r.get('event') in ('proposed', 'confirmed', 'executed'):
            if isinstance(r.get('params'), dict):
                r['params'].pop('member_ids', None); r['params'].pop('template_id', None)
        if r.get('event') == 'result':
            for k in ('template_id', 'face_value_cents', 'requested', 'issued'):
                r['result'].pop(k, None)
    log.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')
    assert used_cents(runtime.home) is None
    who = runtime.member_service.identity('hq-ops-01')
    proposal = {'action': 'issue_coupons', 'params': {'batch_ref': 'QH-B-X', 'template_id': 'QH-MJ-10', 'member_ids': MEMBERS},
                'facts': {'member_count': 3, 'excluded': [], 'face_value_cents': 1000, 'estimated_total_cents': 3000}}
    decision = load_confirmation().decide(proposal, {'limits': runtime.limits, 'identity': {'account_id': 'hq-ops-01', 'role': 'hq_member_ops'}, 'home': str(runtime.home)})
    assert decision.tier == 'deny' and '无法' in decision.reason


def test_audit_repro_log_reads_3000(tmp_path):
    """审计复现日志（真实超时日志形态）直接读出 3000 分。"""
    home = tmp_path / 'audit-home'; home.mkdir()
    rows = [
        {'event': 'proposed', 'draft_id': 'audit-d', 'action': 'issue_coupons',
         'params': {'batch_ref': 'AUDIT-B', 'template_id': 'QH-MJ-10', 'member_ids': ['audit1', 'audit2', 'audit3']}},
        {'event': 'result', 'draft_id': 'audit-d', 'action': 'issue_coupons',
         'result': {'outcome': 'unknown', 'batch_ref': 'AUDIT-B',
                    'reason': '请求没有得到回应，不知道生效没有；只能按业务号查询，不重发'}},
    ]
    (home / 'action_log.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')
    assert used_cents(home) == 3 * 10 * 100
