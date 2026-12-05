"""最小本地测试:身份待核会员(status=unknown)的 relations 也走订单范围过滤。

模拟 Codex 复现的组合:注册 1203 的待核会员,订单跨 1203/9895 两店。
当前绑定数据无此组合,故用桩替身直接驱动 _orders_within_scope 分支。
"""
import importlib.util
import sys
from pathlib import Path

sys.path.insert(0, 'platform')

spec = importlib.util.spec_from_file_location('customer_service', 'customer/w06/service.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def payload(offset, limit):
    all_orders = [
        {'order_id': f'O{ i }', 'store_id': '1203'} for i in range(1, 3)
    ] + [
        {'order_id': 'O9895-1', 'store_id': '9895'},
        {'order_id': 'O1203-3', 'store_id': '1203'},
    ]
    batch = all_orders[offset:offset + limit]
    total = len(all_orders)
    return {
        'status': 'unknown',
        'member_id': 'U-pending-test',
        'orders': batch,
        'page': {'total': total, 'returned': len(batch), 'offset': offset, 'limit': limit,
                 'next_offset': offset + len(batch) if offset + len(batch) < total else None,
                 'complete': offset == 0 and offset + len(batch) >= total},
    }


class Stub:
    def relations(self, args):
        page = args.get('page', {})
        return payload(page.get('offset', 0), page.get('limit', 100))


svc = Stub()
args = {'member_id': 'U-pending-test', 'page': {'offset': 0, 'limit': 100}}
result = mod.CustomerScopedService._orders_within_scope(svc, None, args, {'store_ids': ['1203']})
stores = [o['store_id'] for o in result['orders']]
ids = [o['order_id'] for o in result['orders']]

assert result['status'] == 'unknown', f'status 被改:{result["status"]}'
assert stores == ['1203'] * 3 and set(ids) == {'O1', 'O2', 'O1203-3'}, f'过滤结果异常:{stores} {ids}'
assert result['page']['total'] == 3, f'total 应为本店数 3:{result["page"]}'

full_args = {'member_id': 'U-pending-test', 'page': {'offset': 1, 'limit': 2}}
r2 = mod.CustomerScopedService._orders_within_scope(svc, None, full_args, {'store_ids': ['1203']})
assert [o['order_id'] for o in r2['orders']] == ['O2', 'O1203-3'], f'offset=1 切片异常:{[o["order_id"] for o in r2["orders"]]}'
assert not any(o['store_id'] == '9895' for o in r2['orders'])

print('PASS:unknown 状态保留,orders 全部过滤到授权门店,分页/去重正确(total=3, offset=1 → O2,O1203-3)')
