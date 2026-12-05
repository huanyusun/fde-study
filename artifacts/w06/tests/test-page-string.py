"""第 10 步调优回归:page 以 JSON 字符串传入不再契约失败(GLM 字符串化嵌套对象,真实运行证据 probe-02)。

运行:.venv/bin/python -I artifacts/w06/tests/test-page-string.py [home 路径(可选,做绑定级校验)]
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, 'platform')
from jsonschema import validate as js_validate, ValidationError

import importlib.util
from fde_product.w06.service import ScopedService
_spec = importlib.util.spec_from_file_location('w06_service_page_test', Path(__file__).resolve().parents[3] / 'customer/w06/service.py')
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
CustomerScopedService = _mod.CustomerScopedService

PRODUCT_PAGE = {'type': 'object', 'properties': {'offset': {'type': 'integer', 'minimum': 0},
                                                 'limit': {'type': 'integer', 'minimum': 1, 'maximum': 1000}},
                'additionalProperties': False}
BASE = [{'type': 'function', 'function': {'name': 'member_cohort', 'parameters': {'type': 'object', 'properties': {'page': PRODUCT_PAGE}}},
         },
        {'type': 'function', 'function': {'name': 'get_member', 'parameters': {'type': 'object', 'properties': {'member_id': {'type': 'string'}}}}},
        {'type': 'function', 'function': {'name': 'member_relations', 'parameters': {'type': 'object', 'properties': {'page': PRODUCT_PAGE}}}},
        {'type': 'function', 'function': {'name': 'retrieve_knowledge', 'parameters': {'type': 'object', 'properties': {'query': {'type': 'string'}}}}}]

ok = 0
def check(name, cond):
    global ok
    print(('PASS' if cond else 'FAIL'), ':', name)
    assert cond, name
    ok += 1

# 1) schema 放宽:字符串页通过,对象页通过,坏对象仍拒绝
patched = CustomerScopedService._patch_page_schemas(BASE)
names = {t['function']['name'] for t in patched}
check('工具名集合不变(绑定契约)', names == {'member_cohort', 'get_member', 'member_relations', 'retrieve_knowledge'})
coh_page = next(t for t in patched if t['function']['name'] == 'member_cohort')['function']['parameters']['properties']['page']
js_validate({'offset': 0, 'limit': 100}, coh_page)
js_validate('{"offset":0,"limit":100}', coh_page)
js_validate('{bad json', coh_page)  # 任意字符串都过 schema——坏 JSON 在服务端 _coerce_page 拒绝(带原因)
try:
    js_validate({'offset': -1}, coh_page); raise SystemExit('坏对象不应通过')
except ValidationError:
    pass
check('page schema:对象|JSON 字符串均可,非法仍拒', True)
get_page = next(t for t in patched if t['function']['name'] == 'get_member')['function']['parameters']['properties']
check('get_member 无 page,不受影响', 'page' not in get_page)

# 2) _coerce_page:字符串解析回对象;解析失败给可读错误
r = CustomerScopedService._coerce_page({'page': '{"limit": 100, "offset": 0}', 'start': '2025-09-01'})
check('字符串页解析回对象且其余参数原样', r.get('page') == {'limit': 100, 'offset': 0} and r.get('start') == '2025-09-01')
check('对象页原样直通', CustomerScopedService._coerce_page({'page': {'offset': 0}}) == {'page': {'offset': 0}})
check('无页直通', CustomerScopedService._coerce_page({'start': 'x'}) == {'start': 'x'})
bad = CustomerScopedService._coerce_page({'page': '{bad json'})
check('解析失败返回带原因的 denial', bad.get('status') == 'error' and 'page' in bad.get('reason', '') and bad.get('code') == 'MEMBER_TOOL_CONTRACT_FAILED')
check('ScopedService 仍是父类(范围逻辑不变)', issubclass(CustomerScopedService, ScopedService))

# 3) 可选:绑定级校验(对真实 home 验证四个工具 schema 与校验链)
home = sys.argv[1] if len(sys.argv) > 1 else None
if home:
    from fde_product.w06.runtime import SecureMemberService
    svc = SecureMemberService(Path(home) / 'member-binding.json')
    names2 = {t['function']['name'] for t in svc.tool_schemas}
    check(f'绑定 home({home}) 的 schema 来自客户模块且名集合一致', names2 == names)
    coh_params = next(t for t in svc.tool_schemas if t['function']['name'] == 'member_cohort')['function']['parameters']
    base_args = {'reference_date': '2026-09-01', 'start': '2025-09-01', 'end': '2026-09-01'}
    js_validate({**base_args, 'page': {'offset': 0, 'limit': 100}}, coh_params)   # 真实 pydantic schema($defs 在根)对象页
    js_validate({**base_args, 'page': '{"offset":0,"limit":100}'}, coh_params)    # 字符串页
    try:
        js_validate({**base_args, 'page': {'offset': -1}}, coh_params); raise SystemExit('坏对象不应通过')
    except ValidationError:
        pass
    check('绑定后的 member_cohort:对象页/字符串页通过,坏对象拒绝(整文档校验,$ref 可解析)', True)

print(f'ALL PASS ({ok} checks)')
