"""青禾审计字段（W09 学员写）。把本文件复制为 customer/w09/audit.py 并写好 fields()，产品才会按 W09 版写动作日志。

没有 customer/w09/audit.py 时，动作日志照 W08 版写，W08 的检查与用例都不变；有了它，每一行的 log_version 是
w09-action-log-1，产品先写好第五项（request_id、trace_id），再把 fields() 返回的字段加到这一行，按
contracts/w09/action_log.schema.json 校验（tools/w09.py check 的 A1）。

fields(row, context) 返回要加到这一行的字段：
  operator       ① 操作人：青禾员工账号与岗位，不是助手的会话号，也不是 W06 的测试账号。用青禾统一认证登录时，
                 context['identity_of'](row['account_id']) 给出发起人的身份：employee_no、position、credential_id、role、
                 scope_level、mode（signed_credential）；写成 operator 的 employee_no、position、credential_id、role、scope、
                 identity_source
  data_scope     ② 数据范围：门店编码、W06 策略 ID（context['policy_ref']）、字段级别
  business_refs  ③ 业务单号：能在营销系统里对到这笔业务（发券批次号、打标签的动作号）；executed、result、queried、
                 undone、undo_refused 行必填
  confirmer      ④ confirmed、rejected 行：在 row['confirmer'] 上补工号、岗位、凭证编号、身份来源与确认时间
                 （确认人是当前这一轮登录的人：context['identity']）
row 是产品已写好的这一行（只读副本）；context 有 draft（动作草案，含 params）、home、policy_ref、identity（当前这一轮
登录的人）、identity_of（按账号查本 home 里见过的身份）。第五项关联编号（request_id、trace_id、correlation）由产品写。
员工账号与岗位从哪里来，要按青禾 IT 给的依据写，不由项目组编。
"""


def fields(row, context):
    raise NotImplementedError('按青禾审计字段要求写 operator、data_scope、business_refs，确认行补 confirmer')
