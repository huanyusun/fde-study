"""Customer row scope inside the shared member service: member_cohort, get_member and member_relations.

行范围规则(学员预期③,notes/w06/设计预期.md):
- 圈选越范围:明确拒绝(SCOPE_DENIED)+说明允许范围;不静默缩小。
- 详情/关系越范围:同一口径拒绝,不说明该会员是否存在(含无此会员与注册门店未知两种情形)。
- 注册门店未知的会员:仅总部会员运营(scope_level=company)可看明细。
- 店长无跨店例外。召回资格口径现状=W05 全公司消费指标(未改动);「沿用全公司消费汇总判断资格」是待学员改定、再经老周确认的提案,与学员本店口径临时决定并存于方案第四节,不得视为已定。
"""
import json

from fde_product.w06.policy import denial
from fde_product.w06.service import ScopedService


class CustomerScopedService(ScopedService):
    def schemas(self):
        # 协议层调优(第 10 步,有运行证据):实测 GLM 会把嵌套对象参数字符串化,严格 object schema
        # 在平台 validate 处变成无原因的 MEMBER_TOOL_CONTRACT_FAILED。page 放宽为「对象|JSON 字符串」,
        # 服务端在 scoped_* 入口解析(见 _coerce_page);工具名集合不变,符合绑定契约校验。
        return self._patch_page_schemas(super().schemas())

    @staticmethod
    def _patch_page_schemas(schemas):
        out = []
        for t in schemas:
            t = json.loads(json.dumps(t))
            fn = t.get('function') or {}
            if fn.get('name') in ('member_cohort', 'member_relations'):
                props = (fn.get('parameters') or {}).get('properties') or {}
                page = props.get('page')
                if isinstance(page, dict):
                    note = '分页对象;也接受其 JSON 字符串形式(部分模型会把嵌套对象字符串化),服务端会自动解析。'
                    props['page'] = {'anyOf': [page, {'type': 'string'}],
                                     'description': (page.get('description') or '') + note}
            out.append(t)
        return out

    @staticmethod
    def _coerce_page(args):
        page = args.get('page')
        if not isinstance(page, str):
            return args
        try:
            parsed = json.loads(page)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict):
            return {**args, 'page': parsed}
        return denial('MEMBER_TOOL_CONTRACT_FAILED',
                      'page 应为分页对象(如 {"offset":0,"limit":100})或其 JSON 字符串;本次解析失败,请以对象形式重发。')

    def _scope_desc(self, identity):
        allowed = identity.get('store_ids')
        if allowed is None:
            return '全公司'
        if identity.get('scope_level') == 'store':
            return f'本店(门店 {"、".join(sorted(allowed))})'
        return f'{identity.get("region")}大区({len(allowed)} 家门店)'

    def scoped_cohort(self, args, identity):
        args = self._coerce_page(args)
        if args.get('status') == 'error':
            return args
        allowed = identity.get('store_ids')
        if allowed is None:
            return self.cohort(args)
        asked = set(args.get('store_ids') or ([args['store_id']] if args.get('store_id') else []))
        if asked - set(allowed):
            scope = self._scope_desc(identity)
            return denial('SCOPE_DENIED', f'请求门店超出账号范围(允许:{scope});不缩小请求,请改查允许范围',
                          allowed_scope=scope, member_ids=[])
        return self.cohort(args, scope=allowed)

    def scoped_detail(self, args, identity):
        return self._scoped_member(self.detail, args, identity)

    def scoped_relations(self, args, identity):
        args = self._coerce_page(args)
        if args.get('status') == 'error':
            return args
        result = self._scoped_member(self.relations, args, identity)
        # 所有带 orders 的获准结果都走同一范围过滤(ok 与 unknown=身份待核 都携带订单;保留原 status)
        if isinstance(result, dict) and isinstance(result.get('orders'), list) and identity.get('store_ids') is not None:
            result = self._orders_within_scope(result, args, identity)
        return result

    def _scoped_member(self, call, args, identity):
        allowed = identity.get('store_ids')
        if allowed is None:
            return call(args)
        stores = self.registered_stores(args.get('member_id'))
        if stores and set(stores) & set(allowed):
            return call(args)
        # registered_stores=None 无此会员、[] 注册门店未知、无交集=越范围:三者同一口径拒绝,不透露存在性
        scope = self._scope_desc(identity)
        return denial('SCOPE_DENIED', f'目标会员不在你的数据范围内(允许:{scope})', allowed_scope=scope)

    def _orders_within_scope(self, first, args, identity):
        # 任务书第 4 步:其他门店的订单不给范围受限角色。W05 的 total 恒为全公司订单数,
        # 故全量读取一律从 offset=0 开始(不能用调用方偏移,否则拼接重复/错序)→按授权门店筛→
        # 在客户层按请求 offset/limit 分页,计数只反映授权范围。
        allowed = set(identity['store_ids'])
        page = args.get('page') or {}
        offset, limit = page.get('offset', 0), page.get('limit', 100)
        fetch_args = dict(args)
        fetch_args['page'] = {'offset': 0, 'limit': 1000}
        first = self.relations(fetch_args)
        collected = list(first.get('orders') or [])
        fetched = len(collected)
        while not first.get('page', {}).get('complete', True) and fetched < 200000:
            fetch_args['page'] = {'offset': fetched, 'limit': 1000}
            first = self.relations(fetch_args)
            batch = first.get('orders') or []
            if not batch:
                break
            collected.extend(batch)
            fetched += len(batch)
        kept = [o for o in collected if o.get('store_id') in allowed]
        selected = kept[offset:offset + limit]
        result = dict(first)
        result['orders'] = selected
        result['page'] = {'total': len(kept), 'returned': len(selected), 'offset': offset, 'limit': limit,
                          'next_offset': offset + len(selected) if offset + len(selected) < len(kept) else None,
                          'complete': offset == 0 and offset + len(selected) >= len(kept)}
        return result


def create_service(context):
    return CustomerScopedService(context)
