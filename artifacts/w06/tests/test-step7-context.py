"""第 7 步上下文/顺序/同名/别名/YAML 驱动 的最小测试(artifacts/w06/tests/)。

覆盖 Codex 五验指出的三类缺口:
A. 两遍处理:quote 先于 display_name 出现时仍正确换码(先登记后转换);
B. 同名歧义:两名会员同名,结构化字段各按会员 ID 换码,文本裸姓名不替换(显式跳过);
C. 别名持久化:重启后别名仍进已知姓名(before_model/before_log 覆盖);
D. YAML 驱动:free_text.model='删除'(临时副本)时 quote 整键消失——行为矩阵确由 YAML 驱动。
"""
import importlib.util
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, 'platform')

spec = importlib.util.spec_from_file_location('customer_policy_mod', 'customer/w06/policy.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def make_policy(policy_file='customer/w06/security_policy.yaml'):
    ctx = {'customer_dir': 'customer/w06', 'policy_file': policy_file,
           'fields_file': 'customer/w06/fields.linkml.yaml'}
    return mod.CustomerPolicy(ctx)


ident = {'role': 'hq_member_ops', 'store_ids': None}

# --- A. 顺序无关(quote 在前,display_name 在后) ---
doc = {'policy': {'restriction_evidence': [{'quote': '王志强 180****9318 要求勿电'}]},
       'attributes': {'display_name': '王志强', 'names': ['王志强'],
                      'member_id': 'U485c6c17e0d34702cba0c2ca', 'registered_stores': ['1203']}}
p = make_policy()
out = p.after_result(ident, 'get_member', {}, json.loads(json.dumps(doc)), 'model', None)
s = json.dumps(out, ensure_ascii=False)
assert '王志强' not in s and '180****9318' not in s, f'A 失败:姓名/号码残留 {s[:200]}'
assert '会员' in s, 'A 失败:未换代号'
print('A PASS:quote 在前也正确换码(两遍处理)')

# --- B. 同名歧义:结构化字段各按会员 ID 换码;文本裸姓名以统一占位替代(绝不裸奔) ---
p2 = make_policy()
doc2 = {'a': {'display_name': '李明', 'member_id': 'Uaaa', 'registered_stores': ['1203']},
        'b': {'display_name': '李明', 'member_id': 'Ubbb', 'registered_stores': ['9895']},
        'quote': '李明 说勿扰'}
out2 = p2.after_result(ident, 'get_member', {}, json.loads(json.dumps(doc2)), 'model', None)
s2 = json.dumps(out2, ensure_ascii=False)
assert 'Uaaa' in s2 and 'Ubbb' in s2, 'B 失败:member_id 丢失'
import re
found = re.findall(r'会员[0-9a-f]{8}', s2)
assert len(set(found)) == 2, f'B 失败:同名会员结构化字段未各自换码 {found}'
assert '李明' not in s2, 'B 失败:歧义裸姓名外泄'
assert '[会员姓名]' in s2, 'B 失败:歧义姓名未用统一占位'
print('B PASS:同名各自换码;文本歧义姓名→统一占位,无裸名外泄')

# --- C. 别名持久化 ---
p3 = make_policy()
doc3 = {'display_name': '王志强', 'names': ['王志强', '老王'], 'member_id': 'U485c6c17e0d34702cba0c2ca',
        'registered_stores': ['1203']}
p3.after_result(ident, 'get_member', {}, json.loads(json.dumps(doc3)), 'model', None)
p4 = make_policy()   # 模拟重启:重载映射
assert '老王' in p4._known_names(), 'C 失败:别名未持久化'
scrubbed = p4._clean_text('老王 说勿扰', p4._known_names())
assert '老王' not in scrubbed and '王志强' not in scrubbed, f'C 失败:别名未替换 {scrubbed}'
print('C PASS:别名持久化,重启后 before_model/before_log 仍覆盖')

# --- D. YAML 驱动(临时副本:free_text.model=删除) ---
tmp = Path('work/w06/test-policy-yaml.yaml')
tmp.parent.mkdir(parents=True, exist_ok=True)
src = Path('customer/w06/security_policy.yaml').read_text(encoding='utf-8')
tmp.write_text(src.replace('free_text: {ui: 保留, model: 识别后替换, log: 识别后替换}',
                           'free_text: {ui: 保留, model: 删除, log: 删除}'), encoding='utf-8')
assert 'model: 删除, log: 删除' in tmp.read_text(encoding='utf-8'), 'D 前置:临时副本未改到目标行'
p5 = make_policy(str(tmp))
out5 = p5.after_result(ident, 'get_member', {}, json.loads(json.dumps(doc)), 'model', None)
s5 = json.dumps(out5, ensure_ascii=False)
assert '"quote"' not in s5, f'D 失败:free_text.model=删除 未生效(quote 键仍在) {s5[:200]}'
p6 = make_policy()   # 正本:quote 保留(识别后替换,姓名换码)
out6 = p6.after_result(ident, 'get_member', {}, json.loads(json.dumps(doc)), 'model', None)
s6 = json.dumps(out6, ensure_ascii=False)
assert 'quote' in s6 and '王志强' not in s6, 'D 失败:正本行为异常'
tmp.unlink()
print('D PASS:类别×去向行为确由 YAML 驱动(差异测试生效)')

print('ALL PASS')
