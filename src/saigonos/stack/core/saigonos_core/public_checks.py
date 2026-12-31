# SPDX-License-Identifier: Apache-2.0
from collections.abc import Iterator

from saigonos_core.conditions import ME, names_in
from saigonos_core.entities import Entity, EntityField
from saigonos_core.modeling import Flaw
from saigonos_core.public_forms import PublicForm
from saigonos_core.workflows import DUE_AT, STATE, STATE_AT

NOT_PARENT = "Bảng con được nhập trong form của bảng cha nên không có biểu mẫu công khai."
NO_FIELD = "Bảng không có trường {name}."
TWICE = "Trường {title} được chọn hai lần."
COMPUTED = "Trường {title} do hệ thống tính nên người gửi không điền được."
LISTED = (
    "Trường {title} chọn từ danh sách nội bộ nên không dùng được trong biểu mẫu công khai, để "
    "người ngoài không thấy danh sách này."
)
EDITED = "Trường {title} chỉ một số vai trò được nhập nên không dùng được trong biểu mẫu công khai."
BY_STATE = "Trường {title} hiện theo trạng thái nên không dùng được trong biểu mẫu công khai."
ALONE = "Trường {title} chỉ hiện theo trường {other}. Hãy thêm trường {other} vào biểu mẫu."
NEEDED = (
    "Trường {title} là bắt buộc. Hãy thêm trường này vào biểu mẫu hoặc đặt giá trị mặc định cho nó."
)
NOT_SHOWN = "Trường {title} không hiện được ở trang tra cứu."
HIDDEN = "Trường {title} chỉ một số vai trò được xem nên không hiện ở trang tra cứu."
NO_READER = "Chưa có vai trò nào xem được mọi dòng nên không ai thấy dữ liệu gửi từ biểu mẫu."
MADE = (STATE, STATE_AT, DUE_AT, "created_at", "updated_at")

Path = tuple[str | int, ...]


def field_problem(entity: Entity, field: EntityField, names: set[str]) -> str | None:
    if field.computed:
        return COMPUTED.format(title=field.title)
    if field.type in ("reference", "person"):
        return LISTED.format(title=field.title)
    if field.editors:
        return EDITED.format(title=field.title)
    for name in names_in(field.show_when):
        other = entity.known(name.partition(".")[0])
        if other is not None and other.name not in names:
            text = BY_STATE if other.name == STATE else ALONE
            return text.format(title=field.title, other=other.title)
    return None


def result_problem(entity: Entity, name: str) -> str | None:
    field = entity.field(name)
    if field is None:
        known = name in MADE and entity.shown(name) is not None
        return None if known else NO_FIELD.format(name=name)
    if field.viewers:
        return HIDDEN.format(title=field.title)
    if field.type in ("file", "reference", "person"):
        return NOT_SHOWN.format(title=field.title)
    return None


def twice(entity: Entity, names: list[str], path: Path) -> Iterator[Flaw]:
    for index, name in enumerate(names):
        if name in names[:index]:
            field = entity.shown(name)
            yield Flaw("public_form", (*path, index), TWICE.format(title=field and field.title))


# Trường bắt buộc mà người gửi không điền được thì lần gửi nào cũng bị từ chối
def missing(entity: Entity, names: set[str]) -> Iterator[EntityField]:
    for field in entity.fields:
        given = field.default is not None and field.default != ME
        if not field.required or field.computed or field.name in names or given:
            continue
        if {name.partition(".")[0] for name in names_in(field.show_when)} <= names:
            yield field


def has_reader(entity: Entity) -> bool:
    whole = [rule for rule in entity.access if not (rule.own or rule.unit or rule.person)]
    actions = entity.workflow.actions if entity.workflow else []
    doers = [doer for action in actions for doer in action.by if doer.roles and not doer.unit]
    return any("read" in rule.rights for rule in whole) or bool(doers)


def form_flaws(entity: Entity, form: PublicForm, path: Path) -> Iterator[Flaw]:
    if entity.part_of is not None:
        yield Flaw("public_form", path, NOT_PARENT)
        return
    names = set(form.fields)
    for index, name in enumerate(form.fields):
        field = entity.field(name)
        text = field_problem(entity, field, names) if field else NO_FIELD.format(name=name)
        if text:
            yield Flaw("public_form", (*path, "fields", index), text)
    for field in missing(entity, names):
        yield Flaw("public_form", (*path, "fields"), NEEDED.format(title=field.title))
    for index, name in enumerate(form.results):
        text = result_problem(entity, name)
        if text:
            yield Flaw("public_form", (*path, "results", index), text)
    yield from twice(entity, form.fields, (*path, "fields"))
    yield from twice(entity, form.results, (*path, "results"))
    if not has_reader(entity):
        yield Flaw("public_form", path, NO_READER)


def public_flaws(entities: list[Entity]) -> list[Flaw]:
    return [
        flaw
        for index, entity in enumerate(entities)
        if entity.public is not None
        for flaw in form_flaws(entity, entity.public, (index, "public"))
    ]
