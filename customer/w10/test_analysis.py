"""你的分析模块的测试（学员填写）。先在练习数据包上逐步对：
  .venv/bin/python customer/w10/analysis.py --v3 examples/w10_practice/v3 --v2 examples/w10_practice/v2 --out artifacts/w10_practice
  .venv/bin/python tools/w10.py check --practice --artifacts artifacts/w10_practice --catalog 你的W03指标库catalog.json
再给每个函数写小测试：像 examples/w10_demos/ 那样，造几条能手算出结果的记录，看函数算出的和手算的是否一致。
Run: .venv/bin/python -m pytest customer/w10/test_analysis.py -q"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analysis  # noqa: E402


def test_load_reads_the_practice_package():
    p = Path(__file__).resolve().parents[2] / 'examples/w10_practice'
    D = analysis.load(p / 'v3', p / 'v2')
    assert D['orders'] and D['coupons'] and len(D['manifest_sha256']) == 64
