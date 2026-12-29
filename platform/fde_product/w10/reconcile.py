"""v3 reconciliation (zero model requests). Ships with the v3 package; students can run it.
File and column names are those of the v3 package (see its README_v3.md).

reconcile(package_dir, limits=LIMITS) -> {'passed', 'problems': [{'rule', 'detail'}], 'counts'}

Rules (design README section 8):
  R1  every redemption has its order (ord_no in the CRM or POS order export); the order time is within MAX_MINUTES of the
      redemption time; the order discount (amt_total - amt_pay) is at least the coupon face value
  R2  uploaded_at >= redeemed_at; nothing uploaded after the snapshot
  R3  each batch <= batch_max_members, face <= max_face_value_yuan; monthly issued face total <= monthly_budget_yuan
      (revoked coupons give their face back); each batch has its confirmer and confirmed_at < executed_at
  R4  no member with a contact restriction that blocks SMS (do_not_contact, no_sms, unknown) got a coupon; coupons.csv agrees with action_log.jsonl coupon by coupon
  R5  manifest.json row counts and SHA-256 match the files
"""
import csv, hashlib, json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

LIMITS = {'batch_max_members': 60, 'max_face_value_yuan': 20, 'monthly_budget_yuan': 6000}   # W08 signed limits
MAX_MINUTES = 10
BLOCKING = {'do_not_contact', 'no_sms', 'unknown'}


def _rows(p): return list(csv.DictReader(p.open(encoding='utf-8', newline='')))
def _t(s): return datetime.fromisoformat(s.replace(' ', 'T'))


def reconcile(package_dir, limits=LIMITS):
    P = Path(package_dir); problems = []; counts = {}
    def bad(rule, msg): problems.append({'rule': rule, 'detail': msg})
    man = json.loads((P / 'manifest.json').read_text(encoding='utf-8'))
    for name, h in man['sha256'].items():   # R5
        f = P / name
        if not f.is_file(): bad('R5', f'{name} 不在包里'); continue
        if hashlib.sha256(f.read_bytes()).hexdigest() != h: bad('R5', f'{name} 的 SHA-256 与 manifest 不同')
        if f.suffix == '.csv' and len(_rows(f)) != man['counts'][name]: bad('R5', f'{name} 行数与 manifest 不同')
    if problems: return {'passed': False, 'problems': problems, 'counts': counts}
    snap = _t(man['snapshot_at'])
    orders = {r['ord_no']: r for n in ('crm_order_export_v3.csv', 'pos_order_export_v3.csv') for r in _rows(P / n)}
    batches = {b['batch_ref']: b for b in _rows(P / 'coupon_batches.csv')}
    coupons = {c['coupon_id']: c for c in _rows(P / 'coupons.csv')}
    reds = _rows(P / 'coupon_redemptions.csv'); counts.update(orders=len(orders), batches=len(batches), coupons=len(coupons), redemptions=len(reds))
    face = {b: float(x['face_value_yuan']) for b, x in batches.items()}
    for r in reds:   # R1, R2
        o = orders.get(r['ord_no']); c = coupons.get(r['coupon_id'])
        if o is None or c is None: bad('R1', f"核销 {r['coupon_id']} 找不到订单或券"); continue
        if abs((_t(o['ord_tm']) - _t(r['redeemed_at'])).total_seconds()) > MAX_MINUTES * 60: bad('R1', f"核销 {r['coupon_id']} 与订单时间相差太大")
        if float(o['amt_total']) - float(o['amt_pay']) + 1e-9 < face[c['batch_ref']]: bad('R1', f"订单 {r['ord_no']} 的优惠金额小于券面额")
        if _t(r['uploaded_at']) < _t(r['redeemed_at']): bad('R2', f"核销 {r['coupon_id']} 回传早于核销")
        if _t(r['uploaded_at']) > snap: bad('R2', f"核销 {r['coupon_id']} 回传晚于快照")
    per_batch = defaultdict(int); month = defaultdict(float)
    for c in coupons.values():
        per_batch[c['batch_ref']] += 1
        if c['status'] != 'revoked': month[c['issued_at'][:7]] += face[c['batch_ref']]
    for b, x in batches.items():   # R3
        if per_batch[b] > limits['batch_max_members']: bad('R3', f'批次 {b} 超过单批人数上限')
        if face[b] > limits['max_face_value_yuan']: bad('R3', f'批次 {b} 券面超过上限')
        if not x.get('confirmer') or not x.get('confirmed_at') or _t(x['confirmed_at']) >= _t(x['executed_at']): bad('R3', f'批次 {b} 没有执行前确认')
    for m, v in month.items():
        if v > limits['monthly_budget_yuan'] + 1e-9: bad('R3', f'{m} 发券面额合计 {v} 元，超过每月预算')
    # the main use case reaches members by SMS: do-not-contact, no-SMS and not-yet-known restrictions all keep a member off the list
    dnd = {r['member_id'] for r in _rows(P / 'member_identity.csv') if r.get('member_id') and r.get('contact_restriction') in BLOCKING}
    for c in coupons.values():   # R4
        if c['member_id'] in dnd: bad('R4', f"有联系限制（{'、'.join(sorted(BLOCKING))}）的会员 {c['member_id']} 收到了券")
    logged = set()
    for line in (P / 'action_log.jsonl').read_text(encoding='utf-8').splitlines():
        if not line.strip(): continue
        r = json.loads(line)
        if r.get('action_id') == 'QH-ACT-COUPON-ISSUE' and r.get('event') == 'result':
            logged.update((r.get('result') or {}).get('coupon_ids', []))
    if logged != set(coupons): bad('R4', f'coupons.csv 与动作日志对不上：只在券表 {len(set(coupons) - logged)} 张，只在日志 {len(logged - set(coupons))} 张')
    return {'passed': not problems, 'problems': problems, 'counts': counts}


if __name__ == '__main__':
    import sys
    r = reconcile(sys.argv[1]); print(json.dumps(r, ensure_ascii=False, indent=1)); sys.exit(0 if r['passed'] else 1)
