# SPDX-License-Identifier: Apache-2.0
from collections.abc import Iterable, Iterator

from saigonos_core.conditions import Condition, names_in
from saigonos_core.entities import Entity, EntityField
from saigonos_core.expressions import FormulaError
from saigonos_core.modeling import Flaw, Model

LEAKED = (
    "Trường {title} lấy giá trị từ trường {source} mà chỉ một số vai trò được xem. Hãy giới hạn "
    "người xem của trường {title} trong các vai trò đó."
)
GUESSED = (
    "Trường {source} chỉ một số vai trò được xem, nên người sửa được trường {title} dò ra được giá "
    "trị qua điều kiện này. Hãy giới hạn người nhập trường {title} trong các vai trò đó."
)
NAMING = "Trường {title} làm tên của dòng nên không giới hạn người xem được."
GRANTING = "Trường {title} dùng để cấp quyền nên không giới hạn người xem được."
DUE = "Mọi người xem được dòng đều thấy hạn xử lý nên hạn không lấy từ trường {title} được."
TAKEN = "Lõi dùng tên {name} để đọc bảng {title}. Hãy đặt tên khác."

Path = tuple[str | int, ...]


def read_at(model: Model, entity: Entity, names: Iterable[str]) -> Iterator[EntityField]:
    for name in names:
        link, _, inner = name.partition(".")
        place, through = model.place(entity, name), entity.field(link) if inner else None
        if through is not None:
            yield through
        if place is not None:
            yield place[1]


def leak(field: EntityField, sources: Iterable[EntityField]) -> str | None:
    for source in sources:
        if source.viewers and not (field.viewers and set(field.viewers) <= set(source.viewers)):
            return LEAKED.format(title=field.title, source=source.title)
    return None


def sources_of(model: Model, entity: Entity, field: EntityField) -> Iterator[EntityField]:
    names = [*names_in(field.show_when)]
    if field.type == "formula":
        names += model.formula(entity, field).names
    yield from read_at(model, entity, names)
    rollup = field.rollup
    source = model.entities.get(rollup.table) if rollup else None
    if rollup is None or source is None:
        return
    inner = [rollup.field, rollup.link, *names_in(rollup.where)]
    inner += [pair.to for pair in rollup.match]
    yield from read_at(model, source, [name for name in inner if name])
    yield from read_at(model, entity, [pair.field for pair in rollup.match])


# Các trường mà người dùng sửa thì giá trị cần so đổi theo
def moving(model: Model, entity: Entity, name: str) -> Iterator[EntityField]:
    field = entity.field(name.partition(".")[0])
    if field is None or field.type == "code":
        return
    if field.type != "formula":
        yield field
        return
    for inner in model.formula(entity, field).names:
        yield from moving(model, entity, inner)


def guess(model: Model, entity: Entity, condition: Condition) -> str | None:
    if condition.other is None:
        return None
    sides = (condition.field, condition.other)
    for mine, other in (sides, sides[::-1]):
        for source in read_at(model, entity, [mine]):
            for field in moving(model, entity, other) if source.viewers else ():
                kept = [set(roles) for roles in (field.editors, field.viewers) if roles]
                if not any(roles <= set(source.viewers) for roles in kept):
                    return GUESSED.format(title=field.title, source=source.title)
    return None


def conditions_at(entity: Entity) -> Iterator[tuple[Path, list[Condition]]]:
    for place, rule in enumerate(entity.rules):
        yield ("rules", place, "when"), rule.when
        yield ("rules", place, "check"), rule.check
    for place, action in enumerate(entity.workflow.actions if entity.workflow else []):
        yield ("workflow", "actions", place, "when"), action.when
    for place, item in enumerate(entity.automations):
        yield ("automations", place, "when"), item.when


def own_flaws(model: Model, entity: Entity) -> Iterator[Flaw]:
    for place, field in enumerate(entity.fields):
        text = leak(field, sources_of(model, entity, field))
        if text:
            yield Flaw("field_viewers", ("fields", place, "viewers"), text)
    actions = entity.workflow.actions if entity.workflow else []
    used = {entity.label_field: NAMING}
    people = [rule.person for rule in entity.access]
    people += [doer.person for action in actions for doer in action.by]
    used |= {name: GRANTING for name in people if name}
    for name, text in used.items():
        field = entity.field(name)
        if field is not None and field.viewers:
            where = ("fields", entity.fields.index(field), "viewers")
            yield Flaw("field_viewers", where, text.format(title=field.title))
    for place, state in enumerate(entity.workflow.states if entity.workflow else []):
        field = entity.field((state.deadline and state.deadline.field) or "")
        if field is not None and field.viewers:
            where = ("workflow", "states", place, "deadline", "field")
            yield Flaw("workflow", where, DUE.format(title=field.title))
    for path, conditions in conditions_at(entity):
        for index, condition in enumerate(conditions):
            text = guess(model, entity, condition)
            if text:
                yield Flaw("condition", (*path, index), text)


# Giá trị chỉ một số vai trò được xem không lộ qua trường khác, tên của dòng, hạn hay quy tắc
def viewers_flaws(entities: list[Entity]) -> list[Flaw]:
    model = Model(entities)
    sources = {entity.source: entity for entity in entities if entity.masked}
    flaws: list[Flaw] = []
    for index, entity in enumerate(entities):
        if entity.name in sources:
            text = TAKEN.format(name=entity.name, title=sources[entity.name].title)
            flaws.append(Flaw("field_reserved", (index, "name"), text))
        try:
            flaws += [flaw._replace(path=(index, *flaw.path)) for flaw in own_flaws(model, entity)]
        except FormulaError:
            continue
    return flaws
