# SPDX-License-Identifier: Apache-2.0
import json
import time

import pytest

from saigonos_core.automations import Doing
from saigonos_core.entities import Entity
from saigonos_core.service_requests import RequestError, answer_of, payload_of, target_path

ENTITY = Entity.model_validate(
    {
        "name": "y_kien",
        "title": "Ý kiến",
        "fields": [
            {"name": "ten", "title": "Tên", "type": "text", "max_length": 12},
            {"name": "ghi_chu", "title": "Ghi chú", "type": "long_text"},
            {"name": "so", "title": "Số", "type": "integer"},
            {"name": "tien", "title": "Tiền", "type": "number"},
            {"name": "gap", "title": "Gấp", "type": "boolean"},
            {"name": "ngay", "title": "Ngày", "type": "date"},
            {"name": "luc", "title": "Lúc", "type": "datetime"},
            {
                "name": "muc",
                "title": "Mức",
                "type": "choice",
                "choices": [{"value": "cao", "title": "Ưu tiên cao"}],
            },
        ],
        "access": [{"roles": ["gop-y.quan-ly"], "allow": ["read"]}],
    }
)
GIVEN = {
    "ten": {"value": 'Phòng "2"', "text": 'Phòng "2"'},
    "so": {"value": 1200, "text": "1.200 máy"},
    "gap": {"value": False, "text": "Không"},
    "trong": {"value": None, "text": None},
}


def call(path="/a", method="POST", **parts):
    return Doing.model_validate(
        {"kind": "call", "service": "ai", "method": method, "path": path, **parts}
    )


def test_values_of_row_are_encoded_in_path_and_query():
    doing = call("/don-vi/{ten}/x?so={so}&trong={trong}", "GET")

    path, query = target_path(doing, GIVEN | {"ten": {"text": " CN/01?a=1 "}})

    assert path == "/don-vi/CN%2F01%3Fa%3D1/x"
    assert query == "so=1.200%20m%C3%A1y&trong="


def test_path_needs_its_value():
    with pytest.raises(RequestError, match="Trường trong đang trống"):
        target_path(call("/don-vi/{trong}"), GIVEN)


def test_lone_name_sends_raw_value_and_name_in_sentence_sends_shown_text():
    doing = call(
        json={"so": "{so}", "cau": "Có {so} ở {ten}", "ds": ["{gap}", 1, None], "t": "{trong}"}
    )

    sent = json.loads(payload_of(doing, GIVEN))

    assert sent == {
        "so": 1200,
        "cau": 'Có 1.200 máy ở Phòng "2"',
        "ds": [False, 1, None],
        "t": None,
    }
    assert payload_of(call(), GIVEN) == b""


def taken(field, value, path="kq"):
    doing = call(results=[{"field": field, "path": path}])
    return answer_of(doing, ENTITY, json.dumps({"kq": value}).encode())[field]


@pytest.mark.parametrize(
    ("field", "value", "wanted"),
    [
        ("ten", "  Một  tên\nrất dài dòng ", "Một tên rất "),
        ("ghi_chu", " dòng 1\n\ndòng 2 ", "dòng 1\n\ndòng 2"),
        ("ghi_chu", {"a": 1}, '{"a": 1}'),
        ("ghi_chu", None, None),
        ("ten", "  ", None),
        ("so", 12, "12"),
        ("so", "12.0", "12.0"),
        ("tien", 1e3, "1000.0"),
        ("tien", "-0.5", "-0.5"),
        ("gap", True, "true"),
        ("gap", "Không", "false"),
        ("ngay", "2026-12-31T08:00:00Z", "2026-12-31"),
        ("ngay", "5/9/2026", "2026-09-05"),
        ("luc", "2026-12-31T08:00:00+07:00", "2026-12-31T08:00:00+07:00"),
        ("muc", "ƯU TIÊN CAO.", "cao"),
        ("muc", "cao", "cao"),
    ],
    ids=range(16),
)
def test_answer_fits_type_of_field(field, value, wanted):
    assert taken(field, value) == wanted


def test_moment_without_zone_is_in_zone_of_system(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Ho_Chi_Minh")
    time.tzset()
    try:
        assert taken("luc", "2026-12-31T08:00:00") == "2026-12-31T08:00:00+07:00"
    finally:
        monkeypatch.undo()
        time.tzset()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("so", 1.5),
        ("so", "mười"),
        ("tien", "NaN"),
        ("gap", "có lẽ"),
        ("ngay", "hôm qua"),
        ("ngay", "31/02/2026"),
        ("luc", "08:00"),
        ("muc", "thấp"),
    ],
    ids=range(8),
)
def test_value_of_other_type_is_told(field, value):
    with pytest.raises(
        RequestError, match=rf"ở kq không đưa vào trường {ENTITY.field(field).title}"
    ):
        taken(field, value)


@pytest.mark.parametrize("path", ["khac", "kq.1", "kq.0.ten", "kq.a"])
def test_missing_value_is_told(path):
    with pytest.raises(RequestError, match=f"không có {path}"):
        taken("ten", ["một"], path)


def test_answer_without_results_may_be_anything():
    assert answer_of(call(), ENTITY, b"<html>") == {}
    with pytest.raises(RequestError, match="không trả về JSON"):
        answer_of(call(results=[{"field": "ten", "path": "a"}]), ENTITY, b"<html>")
