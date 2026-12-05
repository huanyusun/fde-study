"""第 8 步小样本抑制的最小测试(逐单元对应人群判定)。

覆盖:人数列自身判定;混合查询逐单元(人数掩、金额掩、大组保留);纯金额按配套人群重放;
退款金额按退款人数;缺组/None fail-closed;总计不误伤;按会员分组拒绝;总部直通。
"""
import importlib.util
import json
import sys

sys.path.insert(0, 'platform')

spec = importlib.util.spec_from_file_location('customer_policy_mod', 'customer/w06/policy.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def make_policy():
    ctx = {'customer_dir': 'customer/w06', 'policy_file': 'customer/w06/security_policy.yaml',
           'fields_file': 'customer/w06/fields.linkml.yaml'}
    return mod.CustomerPolicy(ctx)


store_mgr = {'role': 'store_manager', 'store_ids': ['1203']}
hq = {'role': 'hq_member_ops', 'store_ids': None}


def res(columns, rows, group_by=('store',), status='partial', answer=None):
    r = {'status': status, 'intent': {'metrics': ['x'], 'group_by': list(group_by),
         'start': '2026-08-01', 'end': '2026-09-01', 'filters': []},
         'columns': columns, 'rows': [list(r) for r in rows]}
    if answer is not None:
        r['answer'] = answer
    return r


p = make_policy()

# 1. 人数列 <5 →「少于 5 人」
r1 = p._suppress_small_samples(res(['store', 'buyer_count'], [['店A', 3], ['店B', 12]]), store_mgr)
assert r1['rows'][0][1] == '少于 5 人' and r1['rows'][1][1] == 12, f'1 失败 {r1["rows"]}'
print('1 PASS:人数列 <5 →「少于 5 人」')

# 2. 混合查询逐单元:人数 3 掩人数列,金额单元同组掩;大组全保留
r2 = p._suppress_small_samples(res(['store', 'buyer_count', 'net_sales_cents'],
                                   [['店A', 3, 424242], ['店B', 12, 90000]]), store_mgr)
assert r2['rows'][0][1] == '少于 5 人' and r2['rows'][0][2] == '[已抑制]', f'2 失败 {r2["rows"]}'
assert r2['rows'][1][1] == 12 and r2['rows'][1][2] == 90000, f'2 失败(大组被动) {r2["rows"]}'
print('2 PASS:混合查询低组整行数据单元掩蔽,大组不动')

# 3. answer 一并抑制
r3 = p._suppress_small_samples(res(['store', 'buyer_count'], [['店A', 2]], answer='店A 购买 2 人'), store_mgr)
assert '2 人' not in r3['answer'] and '抑制' in r3['answer'], f'3 失败 {r3["answer"]}'
print('3 PASS:answer 抑制说明,数字不出现在文字里')

# 4. 纯金额:配套 buyer_count 重放,低组金额掩
p4 = make_policy()
p4._query_replay = lambda ic, gb: {'status': 'ok', 'columns': ['store', 'buyer_count'],
                                   'rows': [['店A', 3], ['店B', 12]]}
r4 = p4._suppress_small_samples(res(['store', 'net_sales_cents'], [['店A', 5000], ['店B', 90000]]), store_mgr)
assert r4['rows'][0][1] == '[已抑制]' and r4['rows'][1][1] == 90000, f'4 失败 {r4["rows"]}'
print('4 PASS:纯金额按配套 buyer_count 判定')

# 5. 退款金额按退款人数(不与 buyer_count 混用)
p5 = make_policy()
p5._query_replay = lambda ic, gb: {'status': 'ok', 'columns': ['store', 'refund_buyer_count'],
                                   'rows': [['店X', 2], ['店Y', 9]]}
r5 = p5._suppress_small_samples(res(['store', 'refund_cents'], [['店X', 800], ['店Y', 700]]), store_mgr)
assert r5['rows'][0][1] == '[已抑制]' and r5['rows'][1][1] == 700, f'5 失败 {r5["rows"]}'
print('5 PASS:退款金额按退款人数判定')

# 6. 缺组/None → fail-closed 掩蔽
p6 = make_policy()
p6._query_replay = lambda ic, gb: {'status': 'ok', 'columns': ['store', 'buyer_count'],
                                   'rows': [['店B', 12]]}   # 店A 缺组
r6 = p6._suppress_small_samples(res(['store', 'buyer_count', 'net_sales_cents'],
                                    [['店A', 3, 424242], ['店B', 12, 90000], ['店Z', None, 10]]), store_mgr)
assert r6['rows'][0][1] == '少于 5 人' and r6['rows'][0][2] == '[已抑制]', f'6 失败 {r6["rows"]}'
assert r6['rows'][2][1] == '[已抑制]' and r6['rows'][2][2] == '[已抑制]', f'6 失败(None/缺组) {r6["rows"]}'
print('6 PASS:缺组与 None → fail-closed 掩蔽')

# 7. 总计(无分组)不抑制;按会员分组拒绝;总部直通
r7 = p._suppress_small_samples(res(['buyer_count'], [[3]], group_by=[]), store_mgr)
assert r7['rows'][0][0] == 3, f'7 失败(总计) {r7}'
r8 = p._suppress_small_samples(res(['member_id', 'buyer_count'], [['U1', 3]], group_by=('member_id',)), store_mgr)
assert r8.get('code') == 'SCOPE_DENIED', f'7 失败(按会员) {r8}'
r9 = p._suppress_small_samples(res(['store', 'buyer_count'], [['店A', 3]]), hq)
assert r9['rows'][0][1] == 3, f'7 失败(总部) {r9}'
print('7 PASS:总计直通/按会员拒绝/总部直通')

# 8. 零人数有金额(实例:1144 店 2026-08-22 buyer_count=0、gross=13952):0<k 抑制,gross 无人群掩蔽
r8 = p._suppress_small_samples(res(['store', 'buyer_count', 'gross_cents'],
                                   [['1144', 0, 13952]]), store_mgr)
assert r8['rows'][0][1] == '少于 5 人' and r8['rows'][0][2] == '[已抑制]', f'8 失败 {r8["rows"]}'
print('8 PASS:buyer_count=0 <k 抑制;gross 无法证明人群 → 掩蔽')

# 9. order_count 不是人群指标 → 掩蔽
r9 = p._suppress_small_samples(res(['store', 'order_count'], [['店X', 27]]), store_mgr)
assert r9['rows'][0][1] == '[已抑制]', f'9 失败 {r9["rows"]}'
print('9 PASS:order_count 非人群白名单 → 掩蔽')

print('ALL PASS')
