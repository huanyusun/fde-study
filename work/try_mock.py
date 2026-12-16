"""W08 路线第 4 步：手工试 Mock。在工程根目录运行：python work/try_mock.py <运行记录目录>。
先在另一个终端起 Mock（python tools/w08.py mock --db work/marketing-try-step4-*.sqlite --port 8780）。
十项调用与任务书示例脚本一致；每次请求打印状态码和返回内容的前 160 个字，
并把完整请求/响应摘要（凭据只记用途标签，不记明文）写入 <运行记录目录>/requests_summary.json。不调用模型。"""
import json, sys, time, urllib.error, urllib.request
from pathlib import Path

BASE = 'http://127.0.0.1:8780'
TECH = 'qinghe-tech-demo-token'
ADMIN = 'qinghe-test-admin-token'
TOKEN_LABEL = {TECH: '<技术账号token>', ADMIN: '<管理员token>'}
open_url = urllib.request.build_opener(urllib.request.ProxyHandler({})).open

out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('.')
out_dir.mkdir(parents=True, exist_ok=True)
records = []


def call(title, method, path, body=None, key=None, token=TECH, timeout=5):
    headers = {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'}
    if key:
        headers['Idempotency-Key'] = key
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    started = time.time()
    record = {
        'step': title, 'method': method, 'path': path,
        'request_headers': {k: (TOKEN_LABEL.get(v[7:], v) if k == 'Authorization' and v.startswith('Bearer ') else v)
                            for k, v in headers.items()},
        'request_body': body,
    }
    records.append(record)
    try:
        with open_url(request, timeout=timeout) as r:
            status, replayed, text = r.status, r.headers.get('Idempotent-Replayed'), r.read().decode()
            record['response_headers'] = {k: v for k, v in r.headers.items() if k in ('Idempotent-Replayed', 'Retry-After', 'Content-Type')}
    except urllib.error.HTTPError as e:
        status, replayed, text = e.code, None, e.read().decode()
        record['response_headers'] = {k: v for k, v in e.headers.items() if k in ('Idempotent-Replayed', 'Retry-After', 'Content-Type')}
    except TimeoutError:
        record.update({'exception': 'TimeoutError：客户端等回应超时，不知道生效没有', 'elapsed_ms': round((time.time() - started) * 1000)})
        print(f'{title}: 等回应超时，不知道生效没有')
        return
    except urllib.error.URLError as e:
        record.update({'exception': f'URLError：{e.reason}'})
        print(f'{title}: {e.reason}')
        return
    try:
        parsed = json.loads(text)
    except ValueError:
        parsed = text
    record.update({'status': status, 'idempotent_replayed': replayed,
                   'error_code': parsed.get('code') if isinstance(parsed, dict) else None,
                   'response_body': parsed, 'elapsed_ms': round((time.time() - started) * 1000)})
    print(f'{title}: HTTP {status} replayed={replayed} {text[:160]}')


M = ['U058684ad316fbb99876fb197', 'U18a1dd11a2b8774066495c79']
body = {'batch_ref': 'QH-B-TRY-01', 'template_id': 'QH-MJ-10', 'member_ids': M}
call('1 列模板', 'GET', '/v1/coupon-templates')
call('2 不带幂等键', 'POST', '/v1/coupon-batches', body)
call('3 带键发一次', 'POST', '/v1/coupon-batches', body, key='try-key-01')
call('4 同键同内容再发', 'POST', '/v1/coupon-batches', body, key='try-key-01')
call('5 同键换内容', 'POST', '/v1/coupon-batches', {**body, 'template_id': 'QH-MJ-05'}, key='try-key-01')
call('6 换键用旧业务号', 'POST', '/v1/coupon-batches', body, key='try-key-02')
call('7 打开超时开关', 'POST', '/v1/_test/faults', {'fault': 'timeout_after_commit', 'params': {'seconds': 3}}, token=ADMIN)
call('8 超时的一次发券', 'POST', '/v1/coupon-batches', {**body, 'batch_ref': 'QH-B-TRY-02'}, key='try-key-03', timeout=1)
call('9 按业务号查', 'GET', '/v1/coupon-batches/QH-B-TRY-02')
call('10 目录外的标签', 'POST', '/v1/tag-actions', {'action_ref': 'QH-T-TRY-01', 'member_id': M[0], 'tag': '请勿再联系', 'op': 'add'}, key='try-key-04')

(out_dir / 'requests_summary.json').write_text(
    json.dumps({'base_url': BASE, 'steps': records}, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
print(f'记录已写入 {out_dir / "requests_summary.json"}')
