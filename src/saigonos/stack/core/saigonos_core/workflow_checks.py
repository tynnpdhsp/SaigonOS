# SPDX-License-Identifier: Apache-2.0
from collections.abc import Iterable, Iterator

from saigonos_core.entities import Entity
from saigonos_core.expressions import DATE, DATETIME, FormulaError
from saigonos_core.modeling import Flaw, Model, conditions_flaws
from saigonos_core.workflows import FLOW_NAMES, Action, State, Workflow

NOT_PARENT = "Bảng con đi theo bảng cha nên không có quy trình riêng."
RESERVED = "Bảng có quy trình thì lõi tạo sẵn trường {name}. Hãy đặt tên khác."
TWICE = {
    "states": 'Trạng thái "{name}" được khai báo hai lần.',
    "actions": 'Hành động "{name}" được khai báo hai lần.',
}
NO_STATE = "Không có trạng thái {name} trong quy trình."
UNREACHED = "Chưa có hành động nào đưa dòng tới trạng thái {title}."
STUCK = "Trạng thái đầu tiên phải có ít nhất một hành động để đi tiếp."
REPLACED = (
    "Mỗi trạng thái cũ chỉ được thay bằng một trạng thái và không được trùng trạng thái đang dùng."
)
END_DEADLINE = "Trạng thái {title} là điểm kết thúc nên không có hạn xử lý."
NOT_MOMENT = "Hạn xử lý phải lấy từ một trường ngày hoặc ngày giờ."
NO_THEN = "Không có hành động {name} đi từ trạng thái này để thực hiện khi quá hạn."
ASKS = "Hành động {title} cần người điền thêm nên hệ thống không tự thực hiện được."
NO_ONE = "Hãy chọn người được bấm nút {title}."
NO_PERSON = "Bảng không có trường {name} kiểu person."
NO_FIELD = "Không có trường {name} để điền khi bấm."
COMPUTED = "Trường {title} do hệ thống tính nên không điền được khi bấm."
REPEATED = "Trường {title} được chọn hai lần."
OWNER_VOTES = "Hành động cần nhiều người cùng bấm thì không chọn người tạo dòng."
CODE_AT = (
    "Trường này cấp mã khi tới một trạng thái, nhưng quy trình của bảng không có trạng thái {name}."
)
OWN_MOMENT = "Hạn xử lý không dùng được trường tính từ bảng khác."


def named_twice(items: Iterable[State | Action]) -> Iterator[int]:
    seen = set()
    for index, item in enumerate(items):
        if item.name in seen:
            yield index
        seen.add(item.name)


def deadline_flaws(
    model: Model, entity: Entity, flow: Workflow, state: State, path: tuple[str | int, ...]
) -> Iterator[Flaw]:
    deadline = state.deadline
    if deadline is None:
        return
    if flow.ends(state):
        yield Flaw("workflow", path, END_DEADLINE.format(title=state.title))
        return
    if deadline.field is not None:
        field = entity.field(deadline.field)
        try:
            kind = field and model.kind(entity, field)
        except FormulaError:
            kind = DATE
        if kind not in (DATE, DATETIME):
            yield Flaw("workflow", (*path, "field"), NOT_MOMENT)
        elif field is not None and field.type == "rollup":
            yield Flaw("workflow", (*path, "field"), OWN_MOMENT)
    if deadline.then is not None:
        action = flow.action(deadline.then)
        if action is None or state.name not in action.start:
            yield Flaw("workflow", (*path, "then"), NO_THEN.format(name=deadline.then))
        elif action.fields or action.note == "required" or action.votes is not None:
            yield Flaw("workflow", (*path, "then"), ASKS.format(title=action.title))


def action_flaws(
    model: Model,
    entity: Entity,
    flow: Workflow,
    action: Action,
    path: tuple[str | int, ...],
    automatic: set[str],
) -> Iterator[Flaw]:
    for index, name in enumerate(action.start):
        if flow.state(name) is None:
            yield Flaw("workflow", (*path, "from", index), NO_STATE.format(name=name))
    if flow.state(action.to) is None:
        yield Flaw("workflow", (*path, "to"), NO_STATE.format(name=action.to))
    if not action.by and action.name not in automatic:
        yield Flaw("workflow", (*path, "by"), NO_ONE.format(title=action.title))
    for index, doer in enumerate(action.by):
        field = entity.field(doer.person or "")
        if doer.person is not None and (field is None or field.type != "person"):
            text = NO_PERSON.format(name=doer.person)
            yield Flaw("workflow", (*path, "by", index, "person"), text)
        if doer.own and action.votes is not None:
            yield Flaw("workflow", (*path, "by", index), OWNER_VOTES)
    seen = set()
    for part in ("fields", "optional"):
        for index, name in enumerate(getattr(action, part)):
            field = entity.field(name)
            where = (*path, part, index)
            if field is None:
                yield Flaw("workflow", where, NO_FIELD.format(name=name))
            elif field.computed:
                yield Flaw("workflow", where, COMPUTED.format(title=field.title))
            elif name in seen:
                yield Flaw("workflow", where, REPEATED.format(title=field.title))
            seen.add(name)
    yield from conditions_flaws(model, entity, action.when, (*path, "when"))


def flow_flaws(
    model: Model, entity: Entity, flow: Workflow, path: tuple[str | int, ...]
) -> Iterator[Flaw]:
    if entity.part_of is not None:
        yield Flaw("workflow", path, NOT_PARENT)
        return
    for part, items in (("states", flow.states), ("actions", flow.actions)):
        for index in named_twice(items):
            text = TWICE[part].format(name=items[index].name)
            yield Flaw("workflow", (*path, part, index, "name"), text)
    current = {state.name for state in flow.states}
    replaced = [name for state in flow.states for name in state.replaces]
    if len(set(replaced)) < len(replaced) or set(replaced) & current:
        yield Flaw("workflow", (*path, "states"), REPLACED)
    if flow.existing is not None and flow.existing not in current:
        yield Flaw("workflow", (*path, "existing"), NO_STATE.format(name=flow.existing))
    if flow.ends(flow.first):
        yield Flaw("workflow", (*path, "states", 0), STUCK)
    reached = {action.to for action in flow.actions if set(action.start) - {action.to}}
    for index, state in enumerate(flow.states):
        where = (*path, "states", index)
        if index and state.name not in reached and state.name != flow.existing:
            yield Flaw("workflow", where, UNREACHED.format(title=state.title))
        yield from deadline_flaws(model, entity, flow, state, (*where, "deadline"))
    automatic = {state.deadline.then for state in flow.states if state.deadline is not None}
    automatic = {name for name in automatic if name is not None}
    for index, action in enumerate(flow.actions):
        yield from action_flaws(model, entity, flow, action, (*path, "actions", index), automatic)


def workflow_flaws(entities: list[Entity]) -> list[Flaw]:
    model = Model(entities)
    flaws: list[Flaw] = []
    for index, entity in enumerate(entities):
        flow = entity.workflow
        for place, field in enumerate(entity.fields):
            path = (index, "fields", place)
            if flow is not None and field.name in FLOW_NAMES:
                text = RESERVED.format(name=field.name)
                flaws.append(Flaw("field_reserved", (*path, "name"), text))
            if field.at is not None and (flow is None or flow.state(field.at) is None):
                flaws.append(Flaw("field_pattern", (*path, "at"), CODE_AT.format(name=field.at)))
        if flow is not None:
            flaws += flow_flaws(model, entity, flow, (index, "workflow"))
    return flaws
