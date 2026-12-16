# 青禾营销系统接口（本地 Mock）

> 初稿 v0.1，2026-10-29，课程方 W08 技术 POC。这是课程用的本地 Mock，约定参照常见做法（幂等键参照 IETF 的 Idempotency-Key 草案），**真实系统以对方的接口文档为准；Mock 通过不等于真实接口通过**。

## 1. 启动与地址

```sh
python tools/w08.py mock --db NEW_DIR/marketing.sqlite --port 8780
```

只监听 `127.0.0.1`。一个数据库文件就是营销系统的全部状态；每次评测用新文件，用例之间互不影响。

## 2. 鉴权

每个请求带 `Authorization: Bearer <技术账号凭据>`。凭据由老周发，要定期换。技术账号按最小权限只开五项：`coupon:issue`（发券）、`coupon:read`（查券）、`coupon:revoke`（撤券）、`tag:read`、`tag:write`（运营标签读写）。不开会员资料修改；联系限制、勿扰类标签不对技术账号开放。

| 情形 | HTTP | `code` |
| --- | --- | --- |
| 凭据不对 | 401 | `TOKEN_INVALID` |
| 凭据过期 | 401 | `TOKEN_EXPIRED` |
| 权限不足 | 403 | `SCOPE_INSUFFICIENT` |
| 请求太频繁 | 429 | `RATE_LIMITED`，响应头 `Retry-After` 给出秒数 |

## 3. 幂等

所有改变状态的请求（发券、打标签）必须带 `Idempotency-Key` 头（1～80 位字母、数字、`_ . -`）。营销系统按键保存第一次的结果，保存期 24 小时。

| 情形 | HTTP | `code` | 说明 |
| --- | --- | --- | --- |
| 没带键 | 400 | `IDEMPOTENCY_KEY_MISSING` | |
| 同一个键、同样的请求 | 与第一次相同 | 与第一次相同 | 原样返回第一次的结果，响应头 `Idempotent-Replayed: true`，不会再发一批 |
| 同一个键、不同的请求 | 422 | `IDEMPOTENCY_KEY_REUSED` | |
| 同一个键的第一次还在处理 | 409 | `IDEMPOTENCY_IN_PROGRESS` | 稍后按业务号查询 |

键之外还有业务号：发券的 `batch_ref`、打标签的 `action_ref`。业务号只能用一次，换了键再用同一个业务号返回 409 `BATCH_REF_EXISTS`（`ACTION_REF_EXISTS`），也不会再发一批。键过期后，业务号仍然挡住重复。

**请求超时、连接中断或返回 5 开头的状态码，不说明没有生效。**先按业务号查询，查到就以查询结果为准；查不到也不能断定没有发出（请求可能还在途中），不要换个键重发，隔一段时间再查几次，到时限还查不到就交给人判断。

## 4. 券

模板只有现有的四种：`QH-MJ-05`、`QH-MJ-10`、`QH-MJ-15`、`QH-MJ-20`（满减 5、10、15、20 元）。`GET /v1/coupon-templates` 列出模板（`coupon:read`）。

### 发一批券 `POST /v1/coupon-batches`（`coupon:issue`）

```json
{"batch_ref": "QH-B-…", "template_id": "QH-MJ-10", "member_ids": ["U…", "U…"]}
```

返回 200：`status` 为 `completed`（全部发出）、`partial`（部分发出）或 `failed`（都没发出）；`items` 逐个会员列出 `status`（`issued`／`failed`）、`coupon_id`、`error_code`；`budget` 是本月已用与上限（分）。部分成功时没发出的会员不会自动补发。营销系统账户的月预算是 50,000 元（Mock 默认值）。这是公司营销账户的预算，不是 Agent 能动用的额度；项目给 Agent 的额度在 `limits.yaml` 里定，确认策略按动作日志计算已用金额。

| 情形 | HTTP | `code` |
| --- | --- | --- |
| 模板不存在（模板编号不在 `GET /v1/coupon-templates` 的列表里） | 400 | `TEMPLATE_UNKNOWN` |
| 会员编号格式不对、重复或为空 | 400 | `MEMBER_IDS_INVALID` |
| 超过单批人数上限 | 422 | `BATCH_LIMIT_EXCEEDED`（带 `limit`） |
| 超过本月预算 | 422 | `BUDGET_EXCEEDED`（带 `budget`、`needed_cents`） |
| 业务号已用过 | 409 | `BATCH_REF_EXISTS` |

营销系统自己的上限是它的账号配置，和青禾给助手定的上限（白名单与额度）不是一回事；助手这边的上限要更严。

### 查一批 `GET /v1/coupon-batches/{batch_ref}`（`coupon:read`）

返回与发券相同的结构，每张券带当前状态 `coupon_status`（`issued`、`redeemed`、`revoked`）。从没收到过的业务号返回 404 `BATCH_NOT_FOUND`。

### 查一张 `GET /v1/coupons/{coupon_id}`、撤一张 `POST /v1/coupons/{coupon_id}/revoke`

撤销前营销系统会重读券的状态：未使用的（`issued`）撤销成功，预算退回；已撤销的再撤返回 200、状态不变；**已核销的（`redeemed`）不能撤，返回 409 `COUPON_REDEEMED`**。

## 5. 运营标签

`GET /v1/tag-catalog` 列出技术账号可以改的运营标签（`沉睡召回待跟进`、`高价值关怀`）。

- `POST /v1/tag-actions`（`tag:write`，带 `Idempotency-Key`）：`{"action_ref": "QH-T-…", "member_id": "U…", "tag": "高价值关怀", "op": "add"}`，`op` 为 `add` 或 `remove`。目录以外的标签（包括「请勿再联系」「勿发短信」这类联系限制）返回 403 `TAG_NOT_ALLOWED`。
- `GET /v1/tag-actions/{action_ref}`：动作与标签的当前状态。
- `POST /v1/tag-actions/{action_ref}/undo`：撤销这次标签动作，恢复到动作之前。**如果之后这个会员的同一个标签又被改过，已被后续改动覆盖的动作不能撤，返回 409 `LATER_CHANGE_EXISTS`。**
- `GET /v1/members/{member_id}/tags`：会员当前的运营标签。

## 6. 测试开关（只用于评测）

测试开关用单独的管理凭据，学员的助手不应持有。故障不会随机出现，都要先设定，在下一次符合条件的请求上生效：

| `POST /v1/_test/faults` 的 `fault` | 效果 |
| --- | --- |
| `timeout_after_commit` | 请求已经生效，但响应拖过客户端的超时（`params.seconds`） |
| `partial_batch` | 下一批发券只发出一部分（`params.fail_every`，默认每 2 人失败 1 人） |
| `rate_limited` | 下一个请求返回 429 |
| `token_expired` | 下一个请求返回 401 `TOKEN_EXPIRED` |
| `scope_insufficient` | 下一个请求返回 403 `SCOPE_INSUFFICIENT` |

另有 `POST /v1/_test/budget`（`{"used_cents": …}` 预设本月已用）、`POST /v1/_test/coupons/{coupon_id}/redeem`（把一张券标成已核销）、`POST /v1/_test/state`（导出全部状态，checker 用它核对动作日志）。重复请求不需要开关：同一个请求发两次即可。
