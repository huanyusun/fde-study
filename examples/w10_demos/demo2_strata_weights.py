"""演示二：分层与两种权重（烘焙连锁小数据，和官方数据无关）。两档会员：常来的、很久没来的；被覆盖的一组和比较的一组。
  python examples/w10_demos/demo2_strata_weights.py"""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load():
    with open(HERE / 'demo2_layers.csv', encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f))
    layers = {}
    for r in rows: layers.setdefault(r['layer'], {})[r['group']] = (int(r['entries']), int(r['bought']))
    return layers


def rate(nk): return nk[1] / nk[0]


def pooled(layers):
    """不分层：两档合在一起直接比。"""
    tot = lambda g: (sum(v[g][0] for v in layers.values()), sum(v[g][1] for v in layers.values()))
    return rate(tot('covered')) - rate(tot('comparison'))


def weighted(layers, by):
    """分层：每档里两组相减，再按 by 这一组的人次占比加权合成。"""
    n = sum(v[by][0] for v in layers.values())
    return sum(v[by][0] / n * (rate(v['covered']) - rate(v['comparison'])) for v in layers.values())


if __name__ == '__main__':
    L = load()
    print('合并直接算', round(100 * pooled(L)), '个百分点')
    print('按被覆盖的人次加权', round(100 * weighted(L, 'covered')), '个百分点')
    print('按比较人群的人次加权', round(100 * weighted(L, 'comparison')), '个百分点')
