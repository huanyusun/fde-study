"""演示一：按入组那一刻判断资格，60 天内不重复入组（烘焙连锁小数据，和官方数据无关）。
7 个会员，只看第 0、28、63 天三个判断日。判断日那一刻：已满 60 天没买、此前没收到过券、此前 60 天内没有入组过，算一次入组；
结果是入组后 60 天内（入组那一刻不算，第 60 天末算）有没有买。每人最多买一次，coupon_day 为负表示第 0 天之前就收到了券。
  python examples/w10_demos/demo1_entry_rule.py"""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
JUDGE_DAYS = (0, 28, 63)
WINDOW = 60


def load():
    with open(HERE / 'demo1_members.csv', encoding='utf-8', newline='') as f:
        num = lambda s: int(s) if s else None
        return [{'member': r['member'], 'gap0': int(r['days_since_last_purchase_at_day0']), 'buy': num(r['purchase_day']), 'coupon': num(r['coupon_day'])}
                for r in csv.DictReader(f)]


def days_since_purchase(m, d):
    return d - m['buy'] if m['buy'] is not None and m['buy'] < d else m['gap0'] + d


def entries(members, *, drop_later_coupon=False, no_repeat=True):
    out = []
    for m in members:
        if drop_later_coupon and m['coupon'] is not None: continue          # 错法一：事后看整个时期，收到过券的都删
        last = None
        for d in JUDGE_DAYS:
            if days_since_purchase(m, d) < 60: continue
            if m['coupon'] is not None and m['coupon'] < d: continue        # 只看这一刻以前有没有收到过券
            if no_repeat and last is not None and d - last < WINDOW: continue
            y = int(m['buy'] is not None and d < m['buy'] <= d + WINDOW)
            coupon_in_window = m['coupon'] is not None and d < m['coupon'] <= d + WINDOW
            out.append({'member': m['member'], 'day': d, 'bought': y, 'coupon_in_window': coupon_in_window}); last = d
    return out


def summary(es):
    n, k = len(es), sum(e['bought'] for e in es)
    return {'entries': n, 'members': len({e['member'] for e in es}), 'bought': k, 'rate': round(k / n, 3), 'coupon_in_window': sum(e['coupon_in_window'] for e in es)}


if __name__ == '__main__':
    ms = load()
    for name, kw in (('照规则', {}), ('错法一：事后把收到过券的人都删掉', {'drop_later_coupon': True}), ('错法二：不管 60 天内是否入组过', {'no_repeat': False})):
        print(name, summary(entries(ms, **kw)))
