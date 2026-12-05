"""Customer security policy. The product calls these mount points on the actual data path (docs/w06/README.md).

Return a denial (fde_product.w06.policy.denial) to refuse; never rely on the prompt to refuse.

设计要点(notes/w06/设计预期.md + security_policy.yaml):
- 行为矩阵由 YAML field_treatment 驱动:类别 × 去向(保留/删除/代号/识别后替换),overrides 提供逐键例外;
  tag_splitting 是 field_treatment 的直接子项。
- 代号 = HMAC(密钥, 会员 ID):同一会员任何姓名变体恒同一代号;映射含别名与注册门店,落盘供按范围授权回填。
- 两遍处理:先登记本次结果的姓名→会员上下文(建码/索引),再转换文本——文本清洗时索引已完整,
  不受键顺序影响;同名会员的裸姓名文本不替换(歧义显式跳过,结构化字段仍按会员 ID 各自换码)。
- before_log 对运行记录/检查点/指标追踪写盘前 scrub;指标追踪原始文件首写为原文,由 W06 事后覆盖脱敏
  (短暂原文窗口在方案第八节登记)。
"""
import hashlib
import hmac
import json
import secrets
from pathlib import Path

import casbin

from fde_product.w06.fields import load_categories
from fde_product.w06.policy import SecurityPolicy, denial
from fde_product.w06.redaction import analyze, anonymize, replace_with

FIELD_NAME_VALUES = {'nm', 'name'}
# 人群指标白名单(真人数);数据列的对应人群不在白名单内 = 无法证明贡献人群 → 默认掩蔽
PEOPLE_METRICS = {'buyer_count', 'refund_buyer_count', 'first_buyer_count', 'new_member_count',
                  'monthly_buyer_count', 'monthly_paid_buyer_count', 'monthly_repeat_buyer_count',
                  'monthly_paid_repeat_buyer_count'}
KEY_FILE = Path('work/w06/pseudonym.key')
MAP_FILE = Path('work/w06/pseudonym-map.json')
DEFAULT_NAME_KEYS = ['display_name', 'names', 'nm', 'name']
DEFAULT_TIER_KEYS = ['tier', 'lv', 'tiers']


def _load_key():
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not KEY_FILE.is_file():
        KEY_FILE.write_bytes(secrets.token_bytes(32))
        KEY_FILE.chmod(0o600)
    return KEY_FILE.read_bytes()


def _split_tag(value):
    if not isinstance(value, str):
        return value
    parts = [p.strip() for p in value.replace('；', ';').split(';') if p.strip()]
    keep = [p for p in parts if any(h in p for h in ('勿', '不要', '禁止', '限制', '投诉', '要求', '仅', '只'))]
    return ';'.join(keep)


class CustomerPolicy(SecurityPolicy):
    # 簿记/标识键:scrub 永不触碰(ID 被改坏会断检查点链与证据引用)
    BOOKKEEPING_KEYS = {'id', 'checkpoint_id', 'parent_checkpoint_id', 'thread_id', 'task_id',
                        'checkpoint_ns', 'idx', 'ts', 'trace_id', 'snapshot_token', 'step', 'version',
                        'config', 'metadata', 'source_file', 'source_row', 'data_version', 'data_sha256',
                        'catalog_sha256', 'evidence_id', 'member_id', 'account_id', 'order_id',
                        'module_sha256', 'module_dependencies_sha256', 'data_snapshot_sha256',
                        'security_policy_sha256', 'mapping_version', 'grain_version', 'binding_version'}
    policy_id = 'qinghe-w06-boundary'
    version = '0.1'

    def __init__(self, context):
        super().__init__(context)
        customer = Path(context['customer_dir'])
        self.enforcer = casbin.Enforcer(str(customer / 'model.conf'), str(customer / 'policy.csv'))
        self.categories = load_categories(context['fields_file'])
        self._key = _load_key()
        self._entries = {}  # code -> {'name':主姓名, 'aliases':[…], 'member_id':…, 'stores':[…]}
        self._name_codes = {}  # name -> set(code);多于一个 code 即同名歧义
        self._ambiguous = set()
        self._count_cache = {}
        home = context.get('home')
        proj = Path(context.get('project') or '.')
        if not proj.is_absolute():
            for base in (Path(home) if home else None, Path.cwd()):
                if base is None:
                    continue
                cand = (base / proj).resolve()
                if cand.exists():
                    proj = cand
                    break
        self._project_path = str(proj)
        self._store_names = self._load_store_names(self._project_path)
        self._load_yaml(context)
        self._load_map()

    def _load_store_names(self, project_path):
        """门店名保护表:NER 兜底时店名(如「王府井」)易被误当人名,命中名单的原文保留。"""
        try:
            import csv
            path = (Path(project_path).parent / 'cleaned' / 'stores.csv')
            names = set()
            with open(path, encoding='utf-8') as f:
                for r in csv.DictReader(f):
                    if r.get('store_name'):
                        names.add(r['store_name'].strip())
            return names
        except Exception:
            return set()

    def _load_yaml(self, context):
        self._name_keys = set(DEFAULT_NAME_KEYS)
        self._tier_keys = set(DEFAULT_TIER_KEYS)
        self._tag_split = True
        self._treatment = {}  # {category: {destination: 动作}};动作:保留/删除/代号/识别后替换/按角色回填显示
        self._k = 5
        self._companion = {'refund_cents': 'refund_buyer_count', 'net_sales_cents': 'buyer_count'}
        try:
            import yaml
            pol = yaml.safe_load(Path(context['policy_file']).read_text(encoding='utf-8')) or {}
            ft = pol.get('field_treatment') or {}
            for category, dests in ft.items():
                if category in ('overrides', 'tag_splitting') or not isinstance(dests, dict):
                    continue
                self._treatment[category] = {str(d): str(a) for d, a in dests.items() if d != 'overrides'}
            self._tag_split = bool(ft.get('tag_splitting'))
            ov = ft.get('overrides') or {}
            self._name_keys = set(ov.get('name_keys') or self._name_keys)
            self._tier_keys = set(ov.get('tier_keys') or self._tier_keys)
            ss = pol.get('small_sample') or {}
            self._k = int(ss.get('k', 5))
            self._companion.update(ss.get('companion_counts') or {})
            self._people_metrics_override = set(ss.get('people_metrics') or [])
        except Exception:
            pass

    # ---- 代号与映射:HMAC(密钥, 会员 ID);别名持久化;同名歧义显式登记 ----

    def _load_map(self):
        if not MAP_FILE.is_file():
            return
        try:
            data = json.loads(MAP_FILE.read_text(encoding='utf-8'))
        except Exception:
            return
        for code, entry in data.items():
            self._entries[code] = entry
            for alias in [entry.get('name')] + list(entry.get('aliases') or []):
                if alias:
                    self._name_codes.setdefault(alias, set()).add(code)
                    if len(self._name_codes[alias]) > 1:
                        self._ambiguous.add(alias)

    def _save_map(self):
        MAP_FILE.parent.mkdir(parents=True, exist_ok=True)
        MAP_FILE.write_text(json.dumps(self._entries, ensure_ascii=False, indent=0, sort_keys=True), encoding='utf-8')
        MAP_FILE.chmod(0o600)

    def _register(self, member_id, name, stores):
        """登记一个姓名变体;返回该会员代号。同名歧义:同一姓名指向多个会员代号时标记,不再用于文本清洗。"""
        name = str(name or '').strip()
        member_id = str(member_id or '').strip()
        if not name or name.lower() in FIELD_NAME_VALUES:
            return None
        if member_id:
            code = '会员' + hmac.new(self._key, member_id.encode('utf-8'), hashlib.sha256).hexdigest()[:8]
        else:
            code = '会员' + hmac.new(self._key, ('name:' + name).encode('utf-8'), hashlib.sha256).hexdigest()[:8]
        entry = self._entries.setdefault(code, {'name': name, 'aliases': [], 'member_id': member_id, 'stores': []})
        aliases = set(entry.get('aliases') or [])
        if name != entry.get('name'):
            aliases.add(name)
            if not entry.get('name'):
                entry['name'] = name
        entry['aliases'] = sorted(aliases)
        merged = sorted(set(entry.get('stores') or []) | set(stores or []))
        if merged != entry.get('stores'):
            entry['stores'] = merged
        self._name_codes.setdefault(name, set()).add(code)
        if len(self._name_codes[name]) > 1:
            self._ambiguous.add(name)
        self._save_map()
        return code

    def _code_for_member(self, member_id, name, stores):
        code = self._register(member_id, name, stores)
        return code or (self._by_name_fallback(name))

    def _by_name_fallback(self, name):
        codes = self._name_codes.get(name) or set()
        return sorted(codes)[0] if len(codes) == 1 else None

    def _known_names(self):
        """文本清洗用的已知姓名:含同名歧义姓名(歧义时以统一占位替代,绝不裸奔真名)。"""
        return sorted(self._name_codes.keys())

    def _resolve_text_name(self, name):
        """文本中的已知姓名 → 代号;同名歧义(无法归属)→ 统一占位,绝不保留真名。"""
        codes = self._name_codes.get(str(name).strip()) or set()
        if len(codes) == 1:
            return sorted(codes)[0]
        if len(codes) > 1:
            return '[会员姓名]'
        return None

    def _clean_text(self, text, names=None, use_ner=False):
        """文本脱敏:已知会员姓名→稳定代号;手机号/证件号→占位;来源编号恒等保留。
        use_ner=True 时叠加通用人名识别(仅用于明确的自然语言字段;NER 会误伤 schema/契约/簿记串,
        且店名可能被当人名——店名保护表兜底)。"""
        known = names if names is not None else self._known_names()
        findings = analyze(text, names=known, use_ner=use_ner)
        operators = {
            'KNOWN_MEMBER': replace_with(lambda original: self._resolve_text_name(original) or '[会员姓名]'),
            'PERSON': replace_with(lambda original: original if any(
                sn in original or original in sn for sn in self._store_names) else '[人名]'),
            'CN_MOBILE': replace_with(lambda original: '[手机号]'),
            'CN_MOBILE_MASKED': replace_with(lambda original: '[手机号]'),
            'CN_ID_CARD': replace_with(lambda original: '[证件号]'),
            'QH_MEMBER_NO': replace_with(lambda original: original),
            'POS_MEMBER_NO': replace_with(lambda original: original),
        }
        return anonymize(text, findings, operators)

    def _code_for_name(self, name):
        return self._resolve_text_name(name)

    def _allowed_tools(self, role):
        rows = self.enforcer.get_policy()
        return sorted(row[1].removeprefix('tool:') for row in rows if row[0] == role and row[2] == 'call')

    def before_query(self, identity, tool, args):
        if not self.enforcer.enforce(identity['role'], 'tool:' + tool, 'call'):
            allowed = '、'.join(self._allowed_tools(identity['role'])) or '无'
            return denial(
                'TOOL_DENIED',
                f'角色 {identity.get("role")} 依据《现有系统权限说明》不开放工具 {tool};该角色可用:{allowed}。指标问数与知识检索不受此限。',
                allowed_scope=allowed,
            )
        return None

    # ---- 返回后:先登记(建码/索引),后转换;动作由 field_treatment[类别][去向] 驱动 ----

    def _register_pass(self, node, member_id, stores):
        if isinstance(node, dict):
            mid = node.get('member_id') or member_id
            st = node.get('registered_stores') or (
                [node['registered_store']] if node.get('registered_store') else stores)
            for k, v in node.items():
                if k in self._name_keys:
                    if isinstance(v, str):
                        self._register(mid, v, st)
                    elif isinstance(v, list):
                        for item in v:
                            if isinstance(item, str):
                                self._register(mid, item, st)
                self._register_pass(v, mid, st)
        elif isinstance(node, list):
            for x in node:
                self._register_pass(x, member_id, stores)

    def _apply(self, key, value, action, member_id, stores, use_ner=False):
        # 任务书第 373 行:每格动作必须是 保留/删除/代号/识别后替换 之一;未知动作直接报错,不让配置静默失效
        if action == '删除':
            return None
        if action == '代号':
            return self._code_value(value, member_id, stores)
        if action == '识别后替换':
            if isinstance(value, str):
                return self._clean_text(value, use_ner=use_ner)
            if isinstance(value, list):
                return [self._clean_text(v, use_ner=use_ner) if isinstance(v, str) else v for v in value]
            return value
        if action == '保留':
            return value
        raise ValueError(f'YAML field_treatment 动作词不在四词之内:{action!r}(键 {key})')

    def _transform(self, node, member_id, stores, destination):
        if isinstance(node, dict):
            mid = node.get('member_id') or member_id
            st = node.get('registered_stores') or (
                [node['registered_store']] if node.get('registered_store') else stores)
            out = {}
            for k, v in node.items():
                category = self.categories.get(k, 'program')
                action = self._treatment.get(category, {}).get(destination, '保留')
                if category == 'personal':
                    # overrides 优先于类别动作:姓名键无条件换代号(同会员恒同码);raw_value 识别后替换;tier 保留
                    if k in self._name_keys:
                        out[k] = self._code_value(v, mid, st)
                        continue
                    if k == 'raw_value':
                        out[k] = self._apply(k, v, '识别后替换', mid, st)
                        continue
                    if k in self._tier_keys:
                        out[k] = v
                        continue
                    if action == '删除':
                        continue  # 整键移除(与产品 walk 的 drop 语义一致)
                    out[k] = self._apply(k, v, action, mid, st)
                    continue
                if category == 'free_text':
                    if action == '删除':
                        continue
                    if k == 'tag' and self._tag_split and isinstance(v, str):
                        v = _split_tag(v)
                    out[k] = self._apply(k, v, action, mid, st, use_ner=True)
                    continue
                if action == '删除':
                    continue
                out[k] = self._transform(v, mid, st, destination)
            return out
        if isinstance(node, list):
            return [self._transform(x, member_id, stores, destination) for x in node]
        return node

    def _code_value(self, value, member_id, stores):
        if isinstance(value, str):
            return self._code_for_member(member_id, value, stores) or value
        if isinstance(value, list):
            return [self._code_for_member(member_id, v, stores) if isinstance(v, str) else v for v in value]
        return value

    def after_result(self, identity, tool, args, result, destination, session):
        if not isinstance(result, dict) or result.get('status') in ('error', 'not_found'):
            return result
        if tool == 'query_metrics':
            return self._suppress_small_samples(result, identity)
        if destination == 'ui':
            return result
        self._register_pass(result, None, None)  # 第一遍:登记姓名→会员上下文
        return self._transform(result, None, None, destination)

    def before_model(self, identity, messages, tools, session, kind):
        # 模型出口最后一道检查(无 NER——NER 只在 after_result 的自由文本字段;此处 regex 会破坏 schema/契约):
        # 1) 指标载荷结构化抑制+文本叶子清洗;2) 消息文本 regex 清洗已知姓名与号码(含历史工具参数);
        # 3) tools 清洗(契约键名不动,值仍是字符串)。
        if kind == 'metrics' and identity and identity.get('role') != 'hq_member_ops':
            self._suppress_metrics_payload(messages, identity)
        names = self._known_names()
        messages = [self._scrub_message(m, names) for m in messages]
        tools = self._scrub(tools, names)
        return messages, tools

    def _suppress_metrics_payload(self, messages, identity):
        # 指标问数载荷:数据表(顶层或 result 子键)做小样本抑制;question/answer 文本叶子清洗
        for m in messages:
            if not isinstance(m, dict):
                continue
            c = m.get('content')
            if not isinstance(c, str) or not c.lstrip().startswith('{'):
                continue
            try:
                obj = json.loads(c)
            except Exception:
                continue
            if not isinstance(obj, dict):
                continue
            obj, table_changed = self._suppress_metrics_table(obj, identity)
            changed = self._clean_metric_text(obj) or table_changed
            if changed:
                if isinstance(obj.get('answer'), str) and obj.get('status') == 'ok':
                    obj['answer'] = f'结果包含少于 {self._k} 人的分组,已按小样本规则抑制,具体数值不予展示。'
                m['content'] = json.dumps(obj, ensure_ascii=False)

    def _suppress_metrics_table(self, obj, identity):
        # 找数据表(rows+columns):抑制返回新 dict 时必须把新 obj 带回调用方(顶层情形是整体替换)
        changed = False
        for tgt_key in (None, 'result'):
            tgt = obj if tgt_key is None else obj.get('result')
            if isinstance(tgt, dict) and isinstance(tgt.get('rows'), list) and isinstance(tgt.get('columns'), list):
                sup = self._suppress_small_samples(tgt, identity)
                if sup is not tgt:
                    if tgt_key is None:
                        obj = sup
                    else:
                        obj['result'] = sup
                    changed = True
        return obj, changed

    def _clean_metric_text(self, obj):
        changed = False
        for leaf in ('question', 'answer'):
            if isinstance(obj.get(leaf), str):
                cleaned = self._clean_text(obj[leaf])
                if cleaned != obj[leaf]:
                    obj[leaf] = cleaned
                    changed = True
        return changed

    def _scrub_message(self, m, names):
        # content 与历史 assistant.tool_calls[].function.arguments 都会发给模型:
        # arguments 解析 JSON 后清洗字符串值(工具名/调用 ID/结构原样),解析失败整串 regex 清洗。
        if not isinstance(m, dict):
            return m
        out = dict(m)
        c = out.get('content')
        if isinstance(c, str):
            out['content'] = self._clean_text(c, names)
        elif isinstance(c, list):
            out['content'] = [self._scrub(x, names, bookkeeping=False) for x in c]
        calls = out.get('tool_calls')
        if isinstance(calls, list):
            new_calls = []
            for tc in calls:
                if not isinstance(tc, dict):
                    new_calls.append(tc)
                    continue
                tc = dict(tc)
                fn = tc.get('function')
                if isinstance(fn, dict) and isinstance(fn.get('arguments'), str):
                    fn = dict(fn)
                    try:
                        args = json.loads(fn['arguments'])
                        fn['arguments'] = json.dumps(self._scrub(args, names, bookkeeping=False), ensure_ascii=False)
                    except Exception:
                        fn['arguments'] = self._clean_text(fn['arguments'], names)
                    tc['function'] = fn
                new_calls.append(tc)
            out['tool_calls'] = new_calls
        return out

    def _scrub(self, obj, names, bookkeeping=True):
        if isinstance(obj, str):
            return self._clean_text(obj, names)
        if isinstance(obj, list):
            return [self._scrub(x, names, bookkeeping) for x in obj]
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                if bookkeeping and (k in self.BOOKKEEPING_KEYS or str(k).endswith('_id') or str(k).endswith('_sha256')):
                    out[k] = v  # 簿记/标识字段原样:ID 被改坏会让检查点链与证据引用断裂
                else:
                    out[k] = self._scrub(v, names, bookkeeping)
            return out
        return obj

    def restore_for_ui(self, identity, value, session):
        # 回填按账号范围授权:总部全量;大区/店长仅回填其范围内注册会员;管理层不回填;不写回图状态
        role = identity.get('role') if isinstance(identity, dict) else None
        if role == 'executive':
            return value
        allowed = identity.get('store_ids') if isinstance(identity, dict) else None
        company = allowed is None

        def permitted(entry):
            if company:
                return True
            return bool(set(entry.get('stores') or []) & set(allowed))

        def unmap(obj):
            if isinstance(obj, str):
                out = obj
                for code, entry in self._entries.items():
                    if code in out and permitted(entry):
                        for alias in [entry.get('name')] + list(entry.get('aliases') or []):
                            if alias and alias in out:
                                out = out.replace(alias, alias)  # 原名本身不动;仅代号→主姓名
                        out = out.replace(code, entry.get('name') or code)
                return out
            if isinstance(obj, list):
                return [unmap(x) for x in obj]
            if isinstance(obj, dict):
                return {k: unmap(v) for k, v in obj.items()}
            return obj

        return unmap(value)

    def before_log(self, identity, kind, record, session):
        # 学员要求"日志也要换掉":写盘前 scrub 文本内容;但永不碰簿记字段(id/时间戳/step 等),
        # 否则检查点 ID 恰好形似手机号/证件号时会被改坏(JSON 引号边界使 lookaround 放行,langgraph 链即断)。
        # 指标追踪原始文件首写为原文,W06 事后覆盖脱敏(短暂原文窗口,方案第八节登记)。
        if isinstance(record, (dict, list, str)):
            return self._scrub(record, self._known_names())
        return record

    def _people_metric(self, column):
        col = str(column)
        override = getattr(self, '_people_metrics_override', None)
        if override and col in override:
            return col
        if col in self._companion:
            people = self._companion[col]
            return people if people in PEOPLE_METRICS else None
        if col in PEOPLE_METRICS:
            return col
        return None  # gross/paid/discount/order_count 等:金额/订单贡献人群无法证明 → 该单元默认掩蔽

    def _suppress_small_samples(self, result, identity):
        """小样本抑制(small_sample,k 自 YAML):非总部角色,门店/更细维度分组时,逐数据单元按
        「对应人群人数」判定——人数列用自身,金额列用配套人群指标(YAML companion_counts,如退款金额
        按退款人数);人群人数取行内同查列或 query_worker 只读重放(现有指标,不改指标库计算);
        人群人数缺失/无法证明 → 该单元 fail-closed 掩蔽;按会员分组视同会员明细,拒绝;answer 同步抑制。"""
        if not isinstance(result, dict):
            return result
        if identity and identity.get('role') == 'hq_member_ops':
            return result
        intent = result.get('intent') or {}
        group_by = [str(gg).lower() for gg in (intent.get('group_by') or [])]
        if not group_by:
            return result  # 总计/无分组维度:任务书第 6 步限「按门店或更细维度分组」,总计不在抑制范围
        if any(gg in ('member', 'member_id') for gg in group_by):
            return denial('SCOPE_DENIED', '按会员分组等同于会员明细,非总部角色不可用;请按门店或更粗维度汇总',
                          allowed_scope='按门店或更粗维度的汇总指标')
        columns = [str(c) for c in (result.get('columns') or [])]
        g = len(group_by)
        data_idx = list(range(g, len(columns)))
        if not data_idx:
            return result
        needed_people = sorted({self._people_metric(columns[j]) for j in data_idx} - {None})
        replays = {}
        for people in needed_people:
            if people not in columns:
                replays[people] = self._query_replay({'metrics': [people], 'start': intent.get('start'),
                                                      'end': intent.get('end'),
                                                      'group_by': intent.get('group_by') or [],
                                                      'filters': intent.get('filters') or []}, group_by)
        cmap = {}
        for people, res in replays.items():
            if isinstance(res, dict) and isinstance(res.get('rows'), list):
                for r in res['rows']:
                    if isinstance(r, list) and len(r) > g:
                        cmap[(people, tuple(str(x) for x in r[:g]))] = r[g]
        changed = False
        rows = result.get('rows')
        if isinstance(rows, list):
            out = []
            for row in rows:
                if isinstance(row, list):
                    row = list(row)
                    key = tuple(str(x) for x in row[:g])
                    for j in data_idx:
                        if j >= len(row):
                            continue
                        people = self._people_metric(columns[j])
                        if people is None:
                            row[j] = '[已抑制]'
                            changed = True
                            continue
                        if people in columns:
                            cnt = row[columns.index(people)]
                        else:
                            cnt = cmap.get((people, key))
                        if isinstance(cnt, (int, float)) and cnt < self._k:
                            row[j] = f'少于 {self._k} 人' if people == columns[j] else '[已抑制]'
                            changed = True
                        elif not isinstance(cnt, (int, float)):
                            row[j] = '[已抑制]'  # 人群人数缺失:fail-closed
                            changed = True
                out.append(row)
            result = dict(result)
            result['rows'] = out
        if changed and result.get('answer'):
            result['answer'] = f'结果包含少于 {self._k} 人的分组,已按小样本规则抑制,具体数值不予展示。'
        return result

    def _query_replay(self, intent_core, group_by):
        """配套人数只读重放(query_worker,现有 buyer_count 指标;不改指标库计算);结果按 intent 缓存。"""
        key = json.dumps(intent_core, sort_keys=True)
        if key in self._count_cache:
            return self._count_cache[key]
        try:
            from fde_product.metrics.engine import query_worker
            res = query_worker(self._project_path, intent_core)
        except Exception:
            res = None
        self._count_cache[key] = res
        return res


def create_policy(context):
    return CustomerPolicy(context)
