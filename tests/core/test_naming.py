# SPDX-License-Identifier: Apache-2.0
import pytest

from saigonos_core.manifest import NAME_LENGTH, Manifest
from saigonos_core.naming import app_name, renamed, slug


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("Nghỉ phép", "nghi-phep"),
        ("  Đề nghị   mua sắm (2027) ", "de-nghi-mua-sam-2027"),
        ("Văn bản đến/đi", "van-ban-den-di"),
        ("Quản lý phòng họp và xe công của cơ quan", "quan-ly-phong-hop-va-xe-cong-cua"),
        ("5S", "ung-dung-5s"),
        ("???", "ung-dung"),
        ("PG admin", "ung-dung-pg-admin"),
        ("Core", "core-2"),
    ],
    ids=["co-dau", "khoang-trang", "gach-cheo", "qua-dai", "so", "ky-hieu", "tien-to", "cua-loi"],
)
def test_name_of_app_comes_from_its_title(title, name):
    assert app_name(title, set()) == name
    assert len(name) <= NAME_LENGTH


def test_taken_name_gets_a_number_within_the_limit():
    title = "Quản lý phòng họp và xe công của cơ quan"
    first = app_name(title, set())

    assert app_name("Nghỉ phép", {"nghi-phep", "nghi-phep-2"}) == "nghi-phep-3"
    assert app_name(title, {first}) == "quan-ly-phong-hop-va-xe-cong-2"


def test_slug_reads_letters_written_with_separate_marks():
    assert slug("Nghi\u0309 phe\u0301p") == "nghi-phep"


def test_renamed_app_keeps_everything_but_names_that_carry_the_old_one():
    manifest = {
        "name": "don-tu",
        "title": "don-tu",
        "version": "1.0.0",
        "roles": [{"name": "don-tu.can-bo", "description": "Xử lý đơn"}],
        "entities": [
            {
                "name": "loai_don",
                "title": "Loại đơn",
                "fields": [{"name": "ten", "title": "Tên"}],
                "access": [{"roles": ["don-tu.can-bo"], "allow": ["read"]}],
            }
        ],
        "access": [{"roles": ["don-tu.can-bo"]}],
        "services": [
            {
                "name": "ai",
                "url": "https://ai.example.com",
                "key": "DON_TU_AI_KEY",
                "header": "Authorization",
                "calls": [{"method": "GET", "path": "/models"}],
            }
        ],
    }

    fresh = renamed(manifest, "nghi-phep")

    checked = Manifest.model_validate(fresh)
    assert (checked.name, checked.title) == ("nghi-phep", "don-tu")
    assert checked.roles[0].name == "nghi-phep.can-bo"
    assert checked.entities[0].access[0].roles == checked.access[0].roles == ["nghi-phep.can-bo"]
    assert checked.services[0].key == "NGHI_PHEP_AI_KEY"
    assert manifest["roles"][0]["name"] == "don-tu.can-bo"
