"""G-C1-03's root: when the user names a contact channel, member_cohort carries it. The rule lives in the member_cohort tool
description (W05), the one product-level place every week's engine sends to the model; the W08 system-prompt copy is gone.
The W07 checkpoint's customer prompt keeps its own copy in the same words (customer layer, frozen with that checkpoint)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULE = '用户说了用什么方式联系（打电话、发短信）时，channel 填对应的值（电话 telephone、短信 sms），不能省略'


def test_member_cohort_description_carries_the_channel_rule():
    text = (ROOT / 'platform/fde_product/w05/service.py').read_text(encoding='utf-8')
    assert RULE in text and '用户没提渠道时 channel 不填，只是条件分析' in text


def test_the_product_says_it_in_one_place():
    hits = [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / 'platform/fde_product').rglob('*.py'))
            if 'telephone' in (t := p.read_text(encoding='utf-8')) and '不能省略' in t]
    assert hits == ['platform/fde_product/w05/service.py']
