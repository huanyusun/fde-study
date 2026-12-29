"""演示三：一个回购率的区间，按会员聚类（烘焙连锁小数据，和官方数据无关）。8 个会员、20 人次。
先把 20 人次当成互不相干算一次，再按会员聚类算一次；聚类这一种和课程方的 interval()（platform/fde_product/w10/interval.py）一致。
  python examples/w10_demos/demo3_cluster_interval.py"""
import csv, math, sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'platform'))
from fde_product.w10.interval import interval  # noqa: E402


def load():
    with open(HERE / 'demo3_records.csv', encoding='utf-8', newline='') as f:
        return [(r['member'], int(r['y'])) for r in csv.DictReader(f)]


def se_independent(es):
    n = len(es); p = sum(y for _, y in es) / n
    return math.sqrt(p * (1 - p) / n)


def se_clustered(es):
    """每个会员：回购人次 − 入组次数 × 回购率，平方后求和，除以人次的平方，再乘 g/(g−1)（g 是会员数）。"""
    n = len(es); p = sum(y for _, y in es) / n; s = defaultdict(float)
    for m, y in es: s[m] += y - p
    g = len(s)
    return math.sqrt(sum(v * v for v in s.values()) / n / n * g / (g - 1))


if __name__ == '__main__':
    es = load(); p = sum(y for _, y in es) / len(es)
    for name, se in (('当成互不相干', se_independent(es)), ('按会员聚类', se_clustered(es))):
        print(f'{name}：回购率 {p:.0%}，标准误差 {se:.3f}，区间 ± {196 * se:.1f} 个百分点')
    iv = interval([(m, 'all', y) for m, y in es], {'all': 1.0}, point=p)
    print('课程方 interval() 的标准误差', f"{iv['se']:.3f}")
