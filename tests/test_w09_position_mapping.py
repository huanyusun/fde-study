"""W09 岗位映射：customer/w09/position_roles.yaml 通过契约校验，青禾员工名单的岗位按 W06 权限约定换成角色与范围，
财务应付（HQ-FIN-AP）不在映射里，未列出的岗位登录被拒。"""
from pathlib import Path
import time

import pytest

from fde_product.w06.identity import Directory, IdentityError
from fde_product.w09 import login

ROOT = Path(__file__).resolve().parents[1]


def directory():
    d = Directory.__new__(Directory)
    d.regions = {'华东': ['1203', '1204'], '华北': ['9895']}
    d.known_stores = {'1203', '1204', '9895'}
    return d


def mapping():
    return login.load_mapping(ROOT)


def claims(position, org, jti='j1'):
    return {'sub': 'QH-E-TEST', 'position': position, 'org': org, 'jti': jti, 'exp': time.time() + 60}


def test_mapping_file_matches_schema_and_expected_version():
    m = mapping()
    assert m['mapping_version'] == 'qinghe-position-roles-1'
    assert m['unmapped'] == 'deny'
    assert set(m['positions']) == {'HQ-MKT-OPS', 'REG-MGR', 'STORE-MGR', 'HQ-EXEC'}
    assert 'HQ-FIN-AP' not in m['positions']


@pytest.mark.parametrize('position, org, role, level, region, store_ids', [
    ('HQ-MKT-OPS', 'HQ', 'hq_member_ops', 'company', None, None),
    ('REG-MGR', '华东', 'region_manager', 'region', '华东', ['1203', '1204']),
    ('STORE-MGR', '1203', 'store_manager', 'store', None, ['1203']),
    ('HQ-EXEC', 'HQ', 'executive', 'company', None, None),
])
def test_positions_map_to_expected_role_and_scope(position, org, role, level, region, store_ids):
    who = directory().resolve_claims(claims(position, org), mapping())
    assert who['role'] == role
    assert who['scope_level'] == level
    assert who['region'] == region
    assert who['store_ids'] == store_ids
    assert who['position'] == position and who['employee_no'] == 'QH-E-TEST'
    assert who['mode'] == 'signed_credential'


@pytest.mark.parametrize('position', ['HQ-FIN-AP', 'NOT-A-POSITION'])
def test_unlisted_position_is_denied(position):
    with pytest.raises(IdentityError) as e:
        directory().resolve_claims(claims(position, 'HQ'), mapping())
    assert e.value.code == 'POSITION_UNMAPPED'
