# SPDX-License-Identifier: Apache-2.0
from xml.etree import ElementTree

import pytest
from test_workflows import CHIEF, FLOW, HEAD, STAFF, entity, with_part

from saigonos_core.bpmn import check_processes
from saigonos_core.entities import Entity
from saigonos_core.flow_bpmn import bpmn_of
from saigonos_core.processes import BPMN

DI = "http://www.omg.org/spec/BPMN/20100524/DI"
DC = "http://www.omg.org/spec/DD/20100524/DC"


def drawn(flow=FLOW):
    text = bpmn_of("nghi", "Nghỉ phép", Entity.model_validate(entity(flow)))
    return text, ElementTree.fromstring(text)  # noqa: S314


def ids(root, kind):
    return [item.get("id") for item in root.iter(f"{{{BPMN}}}{kind}")]


def conditions(root):
    return {
        flow.get("id"): (flow.get("name"), "".join(flow.itertext()).strip())
        for flow in root.iter(f"{{{BPMN}}}sequenceFlow")
    }


def test_states_become_steps_and_ends():
    _, root = drawn()
    [process] = root.iter(f"{{{BPMN}}}process")

    assert (process.get("id"), process.get("name")) == ("nghi.flow_don", "Nghỉ phép: Đơn nghỉ")
    assert ids(root, "userTask") == ["s_soan", "s_cho_duyet"]
    assert ids(root, "endEvent") == ["s_dong_y", "s_tu_choi", "e_cho_duyet"]


def test_branches_follow_the_state_reached():
    _, root = drawn()
    found = conditions(root)

    assert found["f_soan_cho_duyet"] == ("Gửi duyệt", "")
    assert found["f_cho_duyet_dong_y"] == ("Duyệt, Tự đồng ý", "${target == 'dong_y'}")
    assert ids(root, "exclusiveGateway") == ["g_cho_duyet"]


def test_deadline_has_two_timers_that_call_the_app():
    text, root = drawn()

    assert ids(root, "boundaryEvent") == ["remind_cho_duyet", "late_cho_duyet"]
    assert 'operaton:property name="function" value="nghi.due_don"' in text
    assert "${due_at}" in text
    [late] = ids(drawn(with_part("cho_duyet", "states", deadline={"after": 1}))[1], "boundaryEvent")
    assert late == "late_cho_duyet"
    assert ids(drawn(with_part("cho_duyet", "states", deadline=None))[1], "boundaryEvent") == []


def test_every_element_is_drawn_without_overlap():
    _, root = drawn()
    [process] = root.iter(f"{{{BPMN}}}process")
    drawn_ids = {item.get("bpmnElement") for item in root.iter(f"{{{DI}}}BPMNShape")}
    edges = {item.get("bpmnElement") for item in root.iter(f"{{{DI}}}BPMNEdge")}

    assert {item.get("id") for item in process} == drawn_ids | edges
    boxes = {
        shape.get("bpmnElement"): [
            float(shape.find(f"{{{DC}}}Bounds").get(name)) for name in ("x", "y", "width", "height")
        ]
        for shape in root.iter(f"{{{DI}}}BPMNShape")
        if not shape.get("bpmnElement").startswith(("late_", "remind_"))
    }
    names = list(boxes)
    for index, one in enumerate(names):
        for other in names[index + 1 :]:
            (x1, y1, w1, h1), (x2, y2, w2, h2) = boxes[one], boxes[other]
            assert x1 + w1 <= x2 or x2 + w2 <= x1 or y1 + h1 <= y2 or y2 + h2 <= y1, (one, other)


def test_file_passes_the_check_of_app_processes(tmp_path):
    text, _ = drawn()
    (tmp_path / "flow-don.bpmn").write_text(text, encoding="utf-8")

    report = check_processes(tmp_path, "nghi", [STAFF, HEAD, CHIEF])
    assert (report.problems, report.warnings) == ([], [])


def test_titles_are_escaped():
    text, _ = drawn(with_part("gui", "actions", title='Gửi <"&">'))

    assert "Gửi &lt;" in text


def test_table_without_workflow_has_no_file():
    with pytest.raises(ValueError, match="don"):
        bpmn_of("nghi", "Nghỉ phép", Entity.model_validate(entity(None, entity()["fields"][:2])))
