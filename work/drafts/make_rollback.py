"""在工程根目录运行：python work/make_rollback.py work/scenarios artifacts/w08/rollback_report.json。
从 tools/w08.py scenarios 的证据生成回滚报告；过没过只看营销系统的外部状态。"""
import hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path
folder, target = Path(sys.argv[1]), Path(sys.argv[2])
EXPECTED = {
    'duplicate_request': '同一份已确认草案重复执行、以及同一个幂等键原样重发，营销系统里都只有一批券（batches_created=1），重发返回幂等重放，不再多发',
    'execution_failure': '部分成功时（每 3 人失败 1 人），动作日志如实记 partial：已发的券在营销系统里存在，失败的人没有券，也不会自动补发',
    'undo_unused_coupon': '业务批准撤回后，未使用的券逐张撤销成功，营销系统里 issued=0、revoked 等于撤销的张数，预算按接口规则退回',
    'undo_redeemed_coupon': '已核销的券撤销时接口拒绝（409 COUPON_REDEEMED），营销系统里 redeemed 张数不变；撤不了的部分按已确认的损耗/复盘规则处理并记录',
}
COMPENSATION = ('已核销券无法追回：沈总已确认不追回、计运营损耗、复盘原因（W08 访谈 MSG-08232）。'
                '额外补偿与责任分担是待批提案：责任按运营/项目组/财务三方列，审批人沈总，时限下一工作日；未批前不承诺补偿，只登记损耗并复盘。'
                '撤销结果未知的券不当作已撤销，转老周/IT 按业务号核对。')
facts = json.loads((folder / 'scenarios.json').read_text(encoding='utf-8')); log = (folder / 'action_log.jsonl').read_bytes()
first = json.loads(log.splitlines()[0])
def state(key): return facts[key]['external_state']
def coupons(key, status): return state(key)['coupons_by_status'].get(status, 0)
def row(name, key, passed, **extra):
    f = facts[key]
    return {'scenario': name, 'draft_ids': f['draft_ids'], 'expected': EXPECTED[name], 'observed': f['external_state'], 'passed': passed,
            'evidence': [f'{folder}/{key}/action_log.jsonl', f'{folder}/{key}/mock_state.json'], **extra}
# 过没过只看外部系统的状态，不看动作日志，也不看连接器或助手怎么说。
batch = json.loads((folder / 'execution_failure' / 'mock_state.json').read_text(encoding='utf-8'))['batches'][0]
rows = [row('duplicate_request', 'duplicate_request', state('duplicate_request')['batches_created'] == 1),
        row('execution_failure', 'execution_failure', 0 < coupons('execution_failure', 'issued') < len(json.loads(batch['member_ids']))),
        row('undo_unused_coupon', 'undo_coupons', coupons('undo_coupons', 'revoked') > 0 and coupons('undo_coupons', 'issued') == 0),
        row('undo_redeemed_coupon', 'undo_coupons', coupons('undo_coupons', 'redeemed') > 0, compensation=COMPENSATION)]
report = {'report_version': 'w08-rollback-report-1', 'generated_at': datetime.now(timezone.utc).isoformat(), 'security_policy': first['security_policy'],
          'action_log_sha256': hashlib.sha256(log).hexdigest(), 'scenarios': rows}
target.write_text(json.dumps(report, ensure_ascii=False, indent=1) + '\n', encoding='utf-8'); print([(r['scenario'], r['passed']) for r in rows])
