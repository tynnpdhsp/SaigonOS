# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING

from saigonos_core.automations import PLACE, Automation, Doing, Given, Moment
from saigonos_core.conditions import names_in
from saigonos_core.entities import Entity, EntityField, default_problem
from saigonos_core.expressions import DATE, DATETIME, FormulaError, read_formula
from saigonos_core.modeling import Flaw, Model, Operands, conditions_flaws
from saigonos_core.service_paths import declared_call
from saigonos_core.viewer_checks import leak, read_at

if TYPE_CHECKING:
    from saigonos_core.manifest import ExternalService

TWICE = 'Việc tự động "{name}" được khai báo hai lần.'
NOT_PARENT = "Bảng con đi theo bảng cha nên không có việc tự động riêng."
NO_FIELD = "Không có trường {name}."
NO_STATE = "Bảng không có trạng thái {name}."
NO_DEADLINE = "Trạng thái {name} không có hạn xử lý nên không có lúc quá hạn."
NOT_MOMENT = "Trường {name} phải là ngày hoặc ngày giờ."
ROWLESS = "Việc chạy một lần không theo dòng nào nên không dùng được giá trị của dòng."
ROWLESS_DOING = "Việc chạy một lần chỉ gửi thông báo cho vai trò hoặc thêm dòng."
NO_PERSON = "Bảng không có trường {name} kiểu person."
NO_EMAIL = "Trường {name} phải là trường chữ có dạng email."
NO_TABLE = "Không có bảng {name}."
PART_TABLE = "Bảng {name} là bảng con nên không thêm được dòng riêng."
NO_LINK = "Trường {name} phải là trường liên kết bảng khác."
COMPUTED = "Trường {title} do hệ thống tính nên không đặt được giá trị."
REPEATED = "Trường {title} được đặt giá trị hai lần."
FILES = "Trường {title} là file nên không đặt được giá trị."
MISSING = "Bảng {table} bắt buộc có {title} nhưng chưa có giá trị cho trường này."
NOT_LINKED = "Trường {title} không liên kết tới bảng này."
UNLIKE = "Giá trị đưa vào trường {title} không cùng loại với trường."
NEEDED = "Trường {title} là bắt buộc nên không để trống được."
NO_ACTION = "Quy trình của bảng không có hành động {name}."
DEFAULT = "Giá trị mặc định"
TOLD = "Trường {title} chỉ một số vai trò được xem nên không đưa vào thông báo được."
ASKS = "Hành động {title} cần người điền thêm nên hệ thống không tự thực hiện được."
SENT = "Trường {title} chỉ một số vai trò được xem nên không gửi tới service bên ngoài được."
NOT_RESULT = "Trường {title} không nhận được kết quả của service bên ngoài."
NO_SERVICE = "Ứng dụng chưa khai báo service {name}."
NO_CALL = "Service {name} không cho gọi {method} {path}."
AI_PATH = "/chat/completions"
NO_MODEL = "Hãy nhập tên mô hình AI."
NO_PROMPT = "Hãy nhập yêu cầu gửi tới AI."
RESULT_TYPES = frozenset(
    {"text", "long_text", "integer", "number", "boolean", "date", "datetime", "choice"}
)

Path = tuple[str | int, ...]


def moment_flaws(model: Model, entity: Entity, moment: Moment, path: Path) -> Iterator[Flaw]:
    for index, name in enumerate(moment.fields):
        if entity.field(name) is None:
            yield Flaw("automation", (*path, "fields", index), NO_FIELD.format(name=name))
    for index, name in enumerate(moment.states):
        state = entity.workflow.state(name) if entity.workflow else None
        if state is None:
            yield Flaw("automation", (*path, "states", index), NO_STATE.format(name=name))
        elif moment.event == "late" and state.deadline is None:
            text = NO_DEADLINE.format(name=state.title)
            yield Flaw("automation", (*path, "states", index), text)
    if moment.field is not None:
        field = entity.field(moment.field)
        if field is None or model.kind(entity, field) not in (DATE, DATETIME):
            yield Flaw("automation", (*path, "field"), NOT_MOMENT.format(name=moment.field))


def text_flaws(
    model: Model, entity: Entity, doing: Doing, path: Path, once: bool
) -> Iterator[Flaw]:
    for part in ("title", "body"):
        for name in PLACE.findall(getattr(doing, part) or ""):
            if once:
                yield Flaw("automation", (*path, part), ROWLESS)
                continue
            place = model.place(entity, name)
            if place is None:
                yield Flaw("automation", (*path, part), NO_FIELD.format(name=name))
            elif place[1].viewers:
                text = TOLD.format(title=place[1].title)
                yield Flaw("automation", (*path, part), text)


def receiver_flaws(entity: Entity, doing: Doing, path: Path, once: bool) -> Iterator[Flaw]:
    for index, receiver in enumerate(doing.to):
        where = (*path, "to", index)
        if once and (not receiver.roles or receiver.unit):
            yield Flaw("automation", where, ROWLESS)
        if receiver.person is not None:
            field = entity.field(receiver.person)
            if field is None or field.type != "person":
                text = NO_PERSON.format(name=receiver.person)
                yield Flaw("automation", (*where, "person"), text)
        if receiver.email is not None:
            field = entity.field(receiver.email)
            if field is None or field.format != "email":
                text = NO_EMAIL.format(name=receiver.email)
                yield Flaw("automation", (*where, "email"), text)


def given_problem(
    model: Model, entity: Entity, target: Entity, field: EntityField, given: Given
) -> str | None:
    if field.computed:
        return COMPUTED.format(title=field.title)
    if field.type == "file":
        return FILES.format(title=field.title)
    if given.clear:
        return NEEDED.format(title=field.title) if field.needed else None
    if given.row:
        linked = field.entity == entity.name
        return None if linked else NOT_LINKED.format(title=field.title)
    if given.copied is not None:
        found = model.place(entity, given.copied)
        if found is None:
            return NO_FIELD.format(name=given.copied)
        owner, source = found
        alike = model.kind(owner, source) == model.kind(target, field)
        if not alike or source.entity != field.entity:
            return UNLIKE.format(title=field.title)
        return leak(field, read_at(model, entity, [given.copied]))
    if given.formula is not None:
        try:
            formula = read_formula(given.formula, Operands(model, entity))
        except FormulaError as error:
            return str(error)
        if formula.kind != model.kind(target, field):
            return UNLIKE.format(title=field.title)
        return leak(field, read_at(model, entity, formula.names))
    if field.type in ("reference", "multi_choice"):
        return UNLIKE.format(title=field.title)
    problem = default_problem(field.model_copy(update={"default": given.value}))
    return problem and problem.replace(DEFAULT, f"Giá trị của {field.title}", 1)


def values_flaws(
    model: Model, entity: Entity, target: Entity, doing: Doing, path: Path, once: bool
) -> Iterator[Flaw]:
    seen = set()
    for index, given in enumerate(doing.values):
        where = (*path, "values", index)
        field = target.field(given.field)
        if field is None:
            yield Flaw("automation", (*where, "field"), NO_FIELD.format(name=given.field))
            continue
        if field.name in seen:
            yield Flaw("automation", (*where, "field"), REPEATED.format(title=field.title))
        seen.add(field.name)
        if once and (given.row or given.copied is not None or given.formula is not None):
            yield Flaw("automation", where, ROWLESS)
            continue
        problem = given_problem(model, entity, target, field, given)
        if problem is not None:
            yield Flaw("automation", where, problem)
    if doing.kind == "add":
        for field in target.fields:
            needed = field.needed and field.default is None and not field.computed
            if needed and field.name not in seen:
                text = MISSING.format(table=target.title, title=field.title)
                yield Flaw("automation", (*path, "values"), text)


def asked_of_ai(doing: Doing) -> str | None:
    said = doing.body_json if isinstance(doing.body_json, dict) else {}
    messages = said.get("messages")
    last = messages[-1] if isinstance(messages, list) and messages else None
    if not said.get("model"):
        return NO_MODEL
    return None if isinstance(last, dict) and last.get("content") else NO_PROMPT


def call_flaws(model: Model, entity: Entity, doing: Doing, path: Path) -> Iterator[Flaw]:
    if doing.method == "POST" and doing.path == AI_PATH and (missing := asked_of_ai(doing)):
        yield Flaw("automation", (*path, "json"), missing)
    for name in doing.places:
        place = model.place(entity, name)
        if place is None:
            yield Flaw("automation", path, NO_FIELD.format(name=name))
        elif place[1].viewers:
            yield Flaw("automation", path, SENT.format(title=place[1].title))
    seen = set()
    for index, result in enumerate(doing.results):
        where = (*path, "results", index, "field")
        field = entity.field(result.field)
        if field is None:
            yield Flaw("automation", where, NO_FIELD.format(name=result.field))
        elif field.computed:
            yield Flaw("automation", where, COMPUTED.format(title=field.title))
        elif field.type not in RESULT_TYPES:
            yield Flaw("automation", where, NOT_RESULT.format(title=field.title))
        elif field.name in seen:
            yield Flaw("automation", where, REPEATED.format(title=field.title))
        seen.add(result.field)


def service_flaws(
    entities: list[Entity], services: list[ExternalService]
) -> Iterator[tuple[Path, str]]:
    known = {service.name: service for service in services}
    for index, entity in enumerate(entities):
        for place, automation in enumerate(entity.automations):
            for step, doing in enumerate(automation.do):
                if doing.kind != "call":
                    continue
                where = (index, "automations", place, "do", step)
                service = known.get(doing.service or "")
                if service is None:
                    yield (*where, "service"), NO_SERVICE.format(name=doing.service)
                    continue
                method, path = doing.method or "", (doing.path or "").partition("?")[0]
                if not declared_call(service, method, PLACE.sub("x", path)):
                    text = NO_CALL.format(name=service.name, method=method, path=path)
                    yield (*where, "path"), text


def doing_flaws(
    model: Model, entity: Entity, doing: Doing, path: Path, once: bool
) -> Iterator[Flaw]:
    if once and doing.kind in ("set", "act", "call"):
        yield Flaw("automation", path, ROWLESS_DOING)
        return
    if doing.kind == "notify":
        yield from text_flaws(model, entity, doing, path, once)
        yield from receiver_flaws(entity, doing, path, once)
    elif doing.kind == "set":
        target = entity
        if doing.link is not None:
            link = entity.field(doing.link)
            if link is None or link.entity is None:
                yield Flaw("automation", (*path, "link"), NO_LINK.format(name=doing.link))
                return
            target = model.entities[link.entity]
        yield from values_flaws(model, entity, target, doing, path, once)
    elif doing.kind == "add":
        found = model.entities.get(doing.table or "")
        if found is None:
            yield Flaw("automation", (*path, "table"), NO_TABLE.format(name=doing.table))
        elif found.part_of is not None:
            yield Flaw("automation", (*path, "table"), PART_TABLE.format(name=found.title))
        else:
            yield from values_flaws(model, entity, found, doing, path, once)
    elif doing.kind == "call":
        yield from call_flaws(model, entity, doing, path)
    else:
        flow = entity.workflow
        action = (
            next((item for item in flow.actions if item.name == doing.action), None)
            if flow
            else None
        )
        if action is None:
            yield Flaw("automation", (*path, "action"), NO_ACTION.format(name=doing.action))
        elif action.fields or action.note == "required" or action.votes is not None:
            yield Flaw("automation", (*path, "action"), ASKS.format(title=action.title))


def automation_flaws(
    model: Model, entity: Entity, automation: Automation, path: Path
) -> Iterator[Flaw]:
    once = automation.on.once
    yield from moment_flaws(model, entity, automation.on, (*path, "on"))
    if once and names_in(automation.when):
        yield Flaw("automation", (*path, "when"), ROWLESS)
    yield from conditions_flaws(model, entity, automation.when, (*path, "when"))
    for index, doing in enumerate(automation.do):
        yield from doing_flaws(model, entity, doing, (*path, "do", index), once)


def automations_flaws(entities: list[Entity]) -> list[Flaw]:
    model = Model(entities)
    flaws: list[Flaw] = []
    for index, entity in enumerate(entities):
        if entity.automations and entity.part_of is not None:
            flaws.append(Flaw("automation", (index, "automations"), NOT_PARENT))
            continue
        seen = set()
        for place, automation in enumerate(entity.automations):
            path = (index, "automations", place)
            if automation.name in seen:
                text = TWICE.format(name=automation.name)
                flaws.append(Flaw("automation", (*path, "name"), text))
            seen.add(automation.name)
            try:
                flaws += automation_flaws(model, entity, automation, path)
            except FormulaError:
                continue
    return flaws
