"""W10 区间：按会员聚类的标准误差与 95% 区间（课程方写好，学员调用；不调用模型）。

可归因增量是几个回购率的线性组合：每一格（某一组、某一期、某一层的入组人次）算一个回购率，再乘它在增量里的系数相加。
差分加权时，一层的四格系数是 +w、−w、−w、+w（w 是这一层的权重），各层加起来就是增量。系数怎样取由你决定，本函数不管。

interval(rows, coef, point=None) -> {'estimate', 'se', 'ci95', 'cells'}
  rows   可迭代，每个元素是一个入组人次 (member_id, cell, y)：会员号、格名（任意可哈希的值，例如 ('treated', '60-89')）、结果 0 或 1
  coef   {格名: 系数}，系数 = 正负号 × 这一格所在层的权重
  point  可选：你自己算出的点估计（比例，不是百分点）。给了就核对它和 Σ 系数 × 该格回购率 是否相同，不同就报错：
         两者不同，说明点估计和区间用的不是同一套格与系数
返回的 estimate、se、ci95 都是比例（0.05 就是 5 个百分点）；cells 是每格的人次、会员数、回购率、方差，供你写进结果或排查。

算法（课程方自己核算也用这一套）：
  每一格的回购率 p = 回购人次 / 入组人次 n。按会员聚类的方差：先把同一会员在这一格里的各次 (y − p) 加起来，平方，
  对会员求和，除以 n²，再乘 g/(g−1)（g 是这一格的会员数，小样本修正）。
  增量的方差 = Σ 系数² × 该格方差。同一会员落在不同格时，格与格之间当作互不相干。
  标准误差 = √方差；95% 区间 = 点估计 ± 1.96 × 标准误差（正态近似）。

输入检查（任一条不满足就抛 ValueError，信息说明是哪一格、哪一行）：
  每一行要有会员号、格名和 0/1 结果；coef 里的每一格都要有数据，数据里的每一格都要在 coef 里；
  每一格至少 2 个会员（1 个会员没法按会员聚类）；系数要是有限的数。
"""
import math
from collections import defaultdict

Z95 = 1.96


def interval(rows, coef, point=None):
    if not isinstance(coef, dict) or not coef: raise ValueError('coef 要是 {格名: 系数} 的字典，不能为空')
    for k, w in coef.items():
        if isinstance(w, bool) or not isinstance(w, (int, float)) or not math.isfinite(w): raise ValueError(f'格 {k!r} 的系数不是有限的数：{w!r}')
    cells = defaultdict(list)
    for i, r in enumerate(rows):
        try: m, k, y = r
        except (TypeError, ValueError): raise ValueError(f'第 {i + 1} 行要是 (会员号, 格名, 结果) 三项：{r!r}') from None
        if m is None or m == '': raise ValueError(f'第 {i + 1} 行没有会员号')
        if isinstance(y, bool): y = int(y)
        if y not in (0, 1): raise ValueError(f'第 {i + 1} 行的结果要是 0 或 1：{y!r}')
        cells[k].append((m, y))
    missing = [k for k in coef if k not in cells]
    if missing: raise ValueError(f'这些格有系数但没有数据（空格）：{missing!r}')
    extra = [k for k in cells if k not in coef]
    if extra: raise ValueError(f'这些格有数据但没有系数：{extra!r}')
    est = var = 0.0; out = {}
    for k, xs in cells.items():
        n = len(xs); p = sum(y for _, y in xs) / n
        s = defaultdict(float)
        for m, y in xs: s[m] += y - p
        g = len(s)
        if g < 2: raise ValueError(f'格 {k!r} 只有 {g} 个会员，没法按会员聚类；检查分层是不是太细')
        v = sum(x * x for x in s.values()) / n / n * g / (g - 1)
        est += coef[k] * p; var += coef[k] ** 2 * v
        out[k] = {'entries': n, 'members': g, 'rate': p, 'var': v}
    if point is not None and abs(point - est) > 1e-9:
        raise ValueError(f'点估计 {point!r} 和 Σ 系数 × 回购率 = {est!r} 不同：点估计和区间用的不是同一套格与系数')
    se = math.sqrt(var)
    return {'estimate': est, 'se': se, 'ci95': [est - Z95 * se, est + Z95 * se], 'cells': out}
