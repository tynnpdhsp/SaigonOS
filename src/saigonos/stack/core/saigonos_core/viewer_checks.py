# SPDX-License-Identifier: Apache-2.0
from collections.abc import Iterable, Iterator
from typing import NamedTuple

from saigonos_core.conditions import UNARY, Condition, names_in
from saigonos_core.entities import Entity, EntityField, Rollup
from saigonos_core.expressions import FormulaError
from saigonos_core.modeling import Flaw, Model

LEAKED = (
    "Trường {title} lấy giá trị từ trường {source} mà chỉ một số vai trò được xem. Hãy giới hạn "
    "người xem của trường {title} trong các vai trò đó."
)
GUESSED = (
    "Trường {source} chỉ một số vai trò được xem, nên người nhập được trường {title} dò ra được "
    "giá trị qua điều kiện này. Hãy giới hạn người nhập trường {title} trong các vai trò đó."
)
COUNTED = (
    "Trường {source} chỉ một số vai trò được xem nên không so sánh được với trường {title}, vì "
    "người thêm dòng dò ra được giá trị."
)
ASKED = (
    "Trường {source} chỉ một số vai trò được xem, nên người bấm {action} dò ra được giá trị khi "
    "điền trường {title}. Hãy bỏ trường {title} khỏi hành động này hoặc chỉ để các vai trò đó bấm."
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


# own: ở ngay dòng này, many: gộp từ nhiều dòng, moves: đổi thì xét lại, known: biết khi thêm dòng
class Input(NamedTuple):
    place: Entity
    field: EntityField
    own: bool
    many: bool
    moves: bool
    known: bool

    @property
    def key(self) -> tuple[str, str]:
        return self.place.name, self.field.name

    @property
    def title(self) -> str:
        return self.field.title if self.own else f"{self.field.title} của bảng {self.place.title}"


class Step(NamedTuple):
    place: Entity
    name: str
    live: bool = False
    own: bool = True
    many: bool = False
    moves: bool = True
    known: bool = True


# Khi ai cũng thấy các số được cộng thì trường tổng còn đổi theo việc chọn dòng nào để cộng
def summed(model: Model, step: Step, rollup: Rollup) -> list[Step]:
    source = model.entities.get(rollup.table)
    if source is None:
        return []
    known = step.known and not rollup.match
    inside = step._replace(place=source, live=False, own=False, many=True, known=known)
    amount = source.field(rollup.field or "")
    if amount is not None and amount.viewers:
        return [inside._replace(name=amount.name)]
    names = [amount and amount.name, rollup.link, *names_in(rollup.where)]
    names += [pair.to for pair in rollup.match]
    found = [inside._replace(name=name) for name in names if name]
    return found + [step._replace(name=pair.field, live=False) for pair in rollup.match]


# Các trường do người dùng nhập mà giá trị của một vế được tính ra từ đó
def inputs(model: Model, entity: Entity, name: str, live: bool) -> Iterator[Input]:
    waiting, seen = [Step(entity, name, live)], set()
    while waiting:
        step = waiting.pop(0)
        link, _, inner = step.name.partition(".")
        known, field = step.place.known(link), step.place.field(link)
        if known is None or (step.place.name, step.name, step.own) in seen:
            continue
        seen.add((step.place.name, step.name, step.own))
        if field is not None and field.type == "formula":
            names = model.formula(step.place, field).names
            waiting += [step._replace(name=name, live=False) for name in names]
        elif field is not None and field.type != "code":
            parts = summed(model, step, field.rollup) if field.rollup is not None else []
            waiting += parts
            if not parts:
                yield Input(step.place, field, step.own, step.many, step.moves, step.known)
        target = model.entities.get(known.entity or "") if inner else None
        if target is not None:
            moves = step.moves and step.live
            waiting.append(Step(target, inner, False, False, step.many, moves, known=False))


class Secret(NamedTuple):
    title: str
    viewers: list[str]
    known: bool
    others: list[Input]


# Người thêm dòng tự điền cả dòng nên lúc đó chỉ editors chặn được, viewers thì chưa
def opening(item: Input, secret: Secret) -> str | None:
    field, title = item.field, item.title
    source, viewers, known, _ = secret
    if field.rollup is not None:
        return COUNTED.format(source=source, title=title)
    entered = item.many or (item.own and not known)
    kept = [field.editors] if entered else [field.editors, field.viewers]
    if not any(roles and set(roles) <= set(viewers) for roles in kept):
        return GUESSED.format(source=source, title=title)
    for action in item.place.workflow.actions if item.place.workflow else []:
        pressed = all(doer.roles and set(doer.roles) <= set(viewers) for doer in action.by)
        if field.name in action.asked and not pressed:
            return ASKED.format(source=source, title=title, action=action.title)
    return None


# Mỗi giá trị kín của điều kiện, cùng các trường khác mà giá trị đó được đem so
def secrets(model: Model, entity: Entity, names: list[str], live: bool) -> Iterator[Secret]:
    sides = [list(inputs(model, entity, name, live)) for name in names]
    both = [item for side in sides for item in side]
    for item in both:
        others = [one for one in both if one.many or one.key != item.key]
        yield Secret(item.title, item.field.viewers, item.known, others)
    for name, side, other in zip(names, sides, sides[::-1], strict=True):
        found = model.place(entity, name)
        if found is not None and found[1].computed and side is not other:
            field, known = found[1], all(item.known for item in side)
            yield Secret(field.title, field.viewers, known, other)


def guess(model: Model, entity: Entity, condition: Condition, live: bool) -> str | None:
    if condition.op in UNARY:
        return None
    for secret in secrets(model, entity, names_in([condition]), live):
        for item in secret.others if secret.viewers else ():
            text = opening(item, secret) if item.moves else None
            if text:
                return text
    return None


# Điều kiện của hành động và việc tự động được xét mọi lần, quy tắc chỉ xét khi dòng đổi
def conditions_at(entity: Entity) -> Iterator[tuple[Path, list[Condition], bool]]:
    for place, field in enumerate(entity.fields):
        if field.required:
            yield ("fields", place, "show_when"), field.show_when, False
    for place, rule in enumerate(entity.rules):
        yield ("rules", place, "when"), rule.when, False
        yield ("rules", place, "check"), rule.check, False
    for place, action in enumerate(entity.workflow.actions if entity.workflow else []):
        yield ("workflow", "actions", place, "when"), action.when, True
    for place, item in enumerate(entity.automations):
        yield ("automations", place, "when"), item.when, True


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
    for path, conditions, live in conditions_at(entity):
        for index, condition in enumerate(conditions):
            text = guess(model, entity, condition, live)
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
