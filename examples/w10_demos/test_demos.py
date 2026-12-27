"""三段演示各一条测试：数和 W10 技术课（V05）讲的一致。Run: .venv/bin/python -m pytest examples/w10_demos -q"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import demo1_entry_rule as d1, demo2_strata_weights as d2, demo3_cluster_interval as d3  # noqa: E402


def test_demo1_entry_rule_and_two_wrong_ways():
    ms = d1.load()
    assert d1.summary(d1.entries(ms)) == {'entries': 8, 'members': 6, 'bought': 4, 'rate': 0.5, 'coupon_in_window': 2}
    one = d1.summary(d1.entries(ms, drop_later_coupon=True)); two = d1.summary(d1.entries(ms, no_repeat=False))
    assert (one['entries'], one['bought']) == (6, 2) and (two['entries'], two['bought']) == (11, 5)


def test_demo2_pooled_and_two_weights():
    L = d2.load()
    assert [round(100 * x) for x in (d2.pooled(L), d2.weighted(L, 'covered'), d2.weighted(L, 'comparison'))] == [37, 27, 9]


def test_demo3_clustered_wider_and_same_as_interval():
    es = d3.load()
    assert round(d3.se_independent(es), 3) == 0.112 and round(196 * d3.se_clustered(es), 1) == 34.7
    assert abs(d3.interval([(m, 'all', y) for m, y in es], {'all': 1.0})['se'] - d3.se_clustered(es)) < 1e-12
