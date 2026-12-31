# SPDX-License-Identifier: Apache-2.0
from collections.abc import Iterable
from contextlib import suppress
from typing import Any, NamedTuple

from saigonos_core.automations import Automation, Doing
from saigonos_core.conditions import (
    FILE,
    LINK,
    LINKS,
    LIST,
    MOVING,
    Condition,
    Subject,
    condition_problem,
    names_in,
)
from saigonos_core.conditions import described as conditions_of
from saigonos_core.entities import PARENT, Entity, EntityField, EntityRule, Rollup
from saigonos_core.expressions import (
    BOOLEAN,
    DATE,
    DATETIME,
    NAMED,
    NUMBER,
    PEOPLE,
    PERSON,
    TEXT,
    TIME,
    Formula,
    FormulaError,
    Operand,
    read_formula,
)
from saigonos_core.public_forms import MOST_FILES
from saigonos_core.screens import Block, MenuItem, View, printed_names
from saigonos_core.workflows import STATE, Workflow

KINDS = {
    "text": TEXT,
    "long_text": TEXT,
    "code": TEXT,
    "choice": TEXT,
    "integer": NUMBER,
    "number": NUMBER,
    "boolean": BOOLEAN,
    "date": DATE,
    "datetime": DATETIME,
    "time": TIME,
    "multi_choice": LIST,
    "reference": LINK,
    "person": PERSON,
    "file": FILE,
}
MANY = {"person": PEOPLE, "reference": LINKS, "file": FILE}
MEASURED = (NUMBER, DATE, DATETIME, TIME)
MATCHED = ("text", "integer", "boolean", "date", "choice", "reference", "person")
COMPARED = {
    "unique": (*MATCHED, "number", "datetime", "time", "code"),
    "no_overlap": (*MATCHED, "code"),
}
LOOP = "Trường {names} tính vòng lẫn nhau."
NOT_NAME = "Trường {title} không cho ra chữ nên không làm tên của dòng được."
LATER = "Điều kiện hiện trường chỉ xét được các trường đứng trước nó trên form."
CHANGING = (
    "Điều kiện này không dùng được ngày hiện tại và người đang thao tác, vì kết quả chỉ được tính "
    "lại khi dòng thay đổi."
)
OWN_ONLY = "Điều kiện chỉ dùng được trường của chính bảng này."

Key = tuple[str, str]


class Flaw(NamedTuple):
    kind: str
    path: tuple[str | int, ...]
    message: str


class LoopError(FormulaError):
    pass


class Model:
    def __init__(self, entities: Iterable[Entity]) -> None:
        self.entities = {entity.name: entity for entity in entities}
        self.formulas: dict[Key, Formula] = {}
        self.kinds: dict[Key, str] = {}
        self.open: list[Key] = []

    def target(self, entity: Entity, link: str) -> Entity:
        field = entity.field(link)
        return self.entities[field.entity or ""] if field else entity

    def kind(self, entity: Entity, field: EntityField) -> str:
        key = (entity.name, field.name)
        if key not in self.kinds:
            if key in self.open:
                names = [
                    item.title for item in entity.fields if (entity.name, item.name) in self.open
                ]
                raise LoopError(LOOP.format(names=", ".join(dict.fromkeys(names))))
            self.open.append(key)
            try:
                self.kinds[key] = self.resolved(entity, field)
            finally:
                self.open.remove(key)
        return self.kinds[key]

    def resolved(self, entity: Entity, field: EntityField) -> str:
        if field.formula is not None:
            formula = read_formula(field.formula, Operands(self, entity))
            self.formulas[entity.name, field.name] = formula
            return formula.kind
        if field.rollup is None:
            return MANY[field.type] if field.many else KINDS[field.type]
        if field.rollup.take in ("min", "max"):
            source = self.entities.get(field.rollup.table)
            found = source and field.rollup.field and source.field(field.rollup.field)
            if source is not None and found:
                return self.kind(source, found)
        return NUMBER

    def formula(self, entity: Entity, field: EntityField) -> Formula:
        self.kind(entity, field)
        return self.formulas[entity.name, field.name]

    def place(self, entity: Entity, path: str) -> tuple[Entity, EntityField] | None:
        name, _, inner = path.partition(".")
        field = entity.known(name)
        if field is None or not inner:
            return field and (entity, field)
        if field.many:
            return None
        target = self.entities.get(field.entity or "")
        found = target and target.known(inner)
        return (target, found) if target is not None and found else None

    def subject(self, entity: Entity, path: str) -> Subject | None:
        found = self.place(entity, path)
        if found is None:
            return None
        owner, field = found
        choices = tuple(choice.value for choice in field.choices or [])
        return Subject(self.kind(owner, field), field.title, choices, field.entity)

    def parts(self, entity: Entity) -> list[Entity]:
        return [item for item in self.entities.values() if item.part_of == entity.name]

    def order(self, entity: Entity) -> list[EntityField]:
        done: list[EntityField] = []

        def visit(field: EntityField) -> None:
            for name in self.formula(entity, field).names:
                other = entity.field(name)
                if other is not None and other.type == "formula" and other not in done:
                    visit(other)
            if field not in done:
                done.append(field)

        for field in entity.fields:
            if field.type == "formula":
                visit(field)
        return done

    def needs(self, key: Key) -> list[Key]:
        entity = self.entities[key[0]]
        field = entity.field(key[1])
        if field is None:
            return []
        if field.rollup is not None:
            pairs = [match.to for match in field.rollup.match]
            names = [field.rollup.field, *names_in(field.rollup.where), *pairs]
            return [(field.rollup.table, name) for name in names if name]
        if key not in self.formulas:
            return []
        return [(entity.name, name) for name in self.formulas[key].names if "." not in name]

    def linked(self, entity: Entity) -> dict[str, list[str]]:
        names = [
            name
            for field in entity.fields
            if field.type == "formula"
            for name in self.formula(entity, field).names
        ]
        names += [name for rule in entity.rules for name in names_in([*rule.when, *rule.check])]
        actions = entity.workflow.actions if entity.workflow else []
        names += [name for action in actions for name in names_in(action.when)]
        names += [name for item in entity.prints for name in printed_names(item)]
        found: dict[str, list[str]] = {}
        for name in names:
            link, _, inner = name.partition(".")
            if inner and inner not in found.setdefault(link, []):
                found[link].append(inner)
        return found

    def settled(self, entity: Entity, rule: EntityRule) -> bool:
        waiting = [name for name in names_in([*rule.when, *rule.check]) if "." not in name]
        seen: set[str] = set()
        while waiting:
            name = waiting.pop()
            field = entity.field(name)
            if name in seen or field is None:
                continue
            seen.add(name)
            if field.type == "rollup":
                return True
            if field.type == "formula":
                waiting += self.formula(entity, field).names
        return False


class Operands:
    def __init__(self, model: Model, entity: Entity) -> None:
        self.model = model
        self.entity = entity

    def get(self, name: str) -> Operand | None:
        found = self.model.place(self.entity, name)
        if found is None:
            return None
        owner, field = found
        titles = [(choice.value, choice.title) for choice in field.choices or []]
        return Operand(self.model.kind(owner, field), tuple(titles))


def match_problem(model: Model, entity: Entity, source: Entity, rollup: Rollup) -> str | None:
    if rollup.link is not None:
        return "Số liệu này dùng link hoặc match, không dùng cả hai."
    for pair in rollup.match:
        own, other = entity.known(pair.field), source.known(pair.to)
        if own is None or own.type not in MATCHED or own.many:
            other = None
        if own is None or other is None or other.many or other.type not in (*MATCHED, "formula"):
            return f"Không ghép được trường {pair.field} với trường {pair.to}."
        if model.kind(entity, own) != model.kind(source, other) or own.entity != other.entity:
            return (
                f"Trường {own.title} và trường {other.title} không cùng loại nên không ghép được."
            )
    return None


def source_of(
    model: Model, entity: Entity, rollup: Rollup
) -> tuple[Entity | None, str, str | None]:
    source = model.entities.get(rollup.table)
    if source is None:
        return None, "", f"Không có bảng {rollup.table} để tính."
    if rollup.match:
        return source, "", match_problem(model, entity, source, rollup)
    if rollup.link is None:
        if source.part_of == entity.name:
            return source, PARENT, None
        return source, "", f"Hãy chọn trường liên kết của bảng {source.title} trỏ về bảng này."
    link = source.field(rollup.link)
    if link is None or link.entity != entity.name:
        return source, "", f"Bảng {source.title} không có trường {rollup.link} trỏ về bảng này."
    return source, link.name, None


def own_flaws(model: Model, entity: Entity, conditions: list[Condition]) -> list[str]:
    found = []
    for condition in conditions:
        if any("." in name for name in names_in([condition])):
            found.append(OWN_ONLY)
            continue
        problem = condition_problem(condition, lambda name: model.subject(entity, name))
        subject = model.subject(entity, condition.field)
        if problem:
            found.append(problem)
        elif subject and (subject.kind, condition.value) in MOVING:
            found.append(CHANGING)
    return found


def rollup_problem(model: Model, entity: Entity, rollup: Rollup) -> str | None:
    source, _, problem = source_of(model, entity, rollup)
    if source is None or problem:
        return problem
    if (rollup.field is None) != (rollup.take == "count"):
        return "Cách đếm dòng không cần trường, các cách khác cần chọn trường để tính."
    if rollup.field is not None:
        field = source.field(rollup.field)
        if field is None:
            return f"Bảng {source.title} không có trường {rollup.field}."
        kind = model.kind(source, field)
        if kind != NUMBER and (rollup.take in ("sum", "avg") or kind not in MEASURED):
            return f"Trường {field.title} không tính được theo cách này."
    return next(iter(own_flaws(model, source, rollup.where)), None)


def conditions_flaws(
    model: Model, entity: Entity, conditions: list[Condition], path: tuple[str | int, ...]
) -> list[Flaw]:
    found = []
    for index, condition in enumerate(conditions):
        try:
            problem = condition_problem(condition, lambda name: model.subject(entity, name))
        except FormulaError:
            continue
        if problem:
            found.append(Flaw("condition", (*path, index), problem))
    return found


def field_flaws(
    model: Model, entity: Entity, field: EntityField, path: tuple[str | int, ...]
) -> list[Flaw]:
    try:
        if field.rollup is not None:
            problem = rollup_problem(model, entity, field.rollup)
            if problem:
                return [Flaw("field_rollup", (*path, "rollup"), problem)]
        model.kind(entity, field)
    except FormulaError as error:
        option = "formula" if field.type == "formula" else "rollup"
        return [Flaw(f"field_{option}", (*path, option), str(error))]
    flaws = conditions_flaws(model, entity, field.show_when, (*path, "show_when"))
    before = [
        other.name for other in entity.fields[: entity.fields.index(field)] if not other.computed
    ]
    before += [STATE] if entity.workflow is not None else []
    flaws += [
        Flaw("condition", (*path, "show_when", index), LATER)
        for index, condition in enumerate(field.show_when)
        if any(name not in before for name in names_in([condition]))
    ]
    return list({flaw.path: flaw for flaw in reversed(flaws)}.values())


def rule_flaws(
    model: Model, entity: Entity, rule: EntityRule, path: tuple[str | int, ...]
) -> list[Flaw]:
    if rule.kind == "check":
        flaws = conditions_flaws(model, entity, rule.when, (*path, "when"))
        return flaws + conditions_flaws(model, entity, rule.check, (*path, "check"))
    try:
        flaws = [
            Flaw("condition", (*path, "when"), text) for text in own_flaws(model, entity, rule.when)
        ]
    except FormulaError:
        return []
    for index, name in enumerate(rule.fields):
        field = entity.known(name)
        if field is None or field.many or field.type not in COMPARED[rule.kind]:
            text = f"Không có trường {name} dùng được cho quy tắc này."
            flaws.append(Flaw("rule_parts", (*path, "fields", index), text))
    if rule.kind == "no_overlap":
        kinds = []
        for name in (rule.start, rule.end):
            field = entity.field(name or "")
            try:
                kinds.append(field and model.kind(entity, field))
            except FormulaError:
                return flaws
        if kinds[0] != kinds[1] or kinds[0] not in (DATE, DATETIME):
            text = "Lúc bắt đầu và lúc kết thúc phải là hai trường cùng loại ngày hoặc ngày giờ."
            flaws.append(Flaw("rule_parts", (*path, "start"), text))
    return flaws


def part_flaws(model: Model, entity: Entity, path: tuple[str | int, ...]) -> list[Flaw]:
    if entity.part_of is None:
        flaws = []
        if not entity.access:
            text = "Bảng chưa cấp quyền cho role nào."
            flaws.append(Flaw("entity_access", (*path, "access"), text))
        for index, access in enumerate(entity.access):
            field = entity.field(access.person or "")
            if access.person is not None and (field is None or field.type != "person"):
                text = f"Bảng không có trường {access.person} kiểu person."
                flaws.append(Flaw("entity_access", (*path, "access", index, "person"), text))
        if model.parts(entity):
            creators = {
                role for rule in entity.access if "create" in rule.rights for role in rule.roles
            }
            readers = {
                role for rule in entity.access if "read" in rule.rights for role in rule.roles
            }
            for role in sorted(creators - readers):
                text = f"Role {role} thêm được dòng có bảng con nên phải có cả quyền read."
                flaws.append(Flaw("entity_access", (*path, "access"), text))
        return flaws
    parent = model.entities.get(entity.part_of)
    if parent is None or parent is entity or parent.part_of is not None:
        text = "Bảng cha phải là một bảng khác và không phải bảng con."
        return [Flaw("entity_part", (*path, "part_of"), text)]
    if entity.comments:
        text = "Bảng con không có trang riêng nên không dùng phần trao đổi."
        return [Flaw("entity_part", (*path, "comments"), text)]
    if entity.access:
        text = "Bảng con có quyền theo bảng cha nên không khai quyền riêng."
        return [Flaw("entity_access", (*path, "access"), text)]
    return []


def loop_flaws(model: Model, places: dict[Key, tuple[str | int, ...]]) -> list[Flaw]:
    flaws = []
    for start in places:
        waiting, seen = model.needs(start), set()
        while waiting:
            key = waiting.pop()
            if key == start:
                field = model.entities[start[0]].field(start[1])
                text = LOOP.format(names=field.title if field else start[1])
                option = "rollup" if field and field.rollup else "formula"
                flaws.append(Flaw(f"field_{option}", (*places[start], option), text))
                break
            if key not in seen and key[0] in model.entities:
                seen.add(key)
                waiting += model.needs(key)
    return flaws


def label_flaws(model: Model, entity: Entity, path: tuple[str | int, ...]) -> list[Flaw]:
    field = entity.field(entity.label or "")
    if field is None or field.type != "formula":
        return []
    with suppress(FormulaError):
        if model.kind(entity, field) != TEXT:
            return [Flaw("entity_label", (*path, "label"), NOT_NAME.format(title=field.title))]
    return []


def model_flaws(entities: list[Entity]) -> list[Flaw]:
    model = Model(entities)
    flaws: list[Flaw] = []
    places: dict[Key, tuple[str | int, ...]] = {}
    for index, entity in enumerate(entities):
        flaws += part_flaws(model, entity, (index,))
        flaws += label_flaws(model, entity, (index,))
        taken = {f"{field.name}{NAMED}" for field in entity.fields if field.type == "person"}
        for place, field in enumerate(entity.fields):
            path = (index, "fields", place)
            found = field_flaws(model, entity, field, path)
            flaws += found
            if field.name in taken:
                text = (
                    f"Lõi dùng tên {field.name} để lưu họ tên của trường person. Hãy đặt tên khác."
                )
                flaws.append(Flaw("field_reserved", (*path, "name"), text))
            if field.type in ("formula", "rollup") and not found:
                places[entity.name, field.name] = path
        names: set[str] = set()
        for place, rule in enumerate(entity.rules):
            path = (index, "rules", place)
            if rule.name in names:
                text = f'Quy tắc "{rule.name}" được khai báo hai lần.'
                flaws.append(Flaw("duplicate_rule", (*path, "name"), text))
            names.add(rule.name)
            flaws += rule_flaws(model, entity, rule, path)
    return flaws + loop_flaws(model, places)


def described_field(model: Model, entity: Entity, field: EntityField) -> dict[str, Any]:
    found = field.model_dump(exclude_none=True)
    if field.type in ("text", "long_text"):
        found["max_length"] = field.longest
    if field.type in ("formula", "rollup"):
        found["result"] = model.kind(entity, field)
        scale = 0 if field.rollup and field.rollup.take == "count" else field.scale
        found |= {} if scale is None else {"decimals": scale}
    if field.type == "formula":
        formula = model.formula(entity, field)
        found |= {"tree": formula.tree, "names": list(formula.names), "given": list(formula.given)}
    return found


def described_flow(flow: Workflow) -> dict[str, Any]:
    states = [
        state.model_dump(include={"name", "title", "color", "editable", "handover"})
        | {"deadline": state.deadline and state.deadline.model_dump(exclude_none=True)}
        | {"end": flow.ends(state)}
        for state in flow.states
    ]
    actions = [
        action.model_dump(exclude={"when", "style"})
        | {"when": conditions_of(action.when), "style": action.shown_style}
        for action in flow.actions
    ]
    return {"states": states, "actions": actions}


# Mô tả cho người chưa đăng nhập, chỉ gồm các trường của biểu mẫu và của trang tra cứu
def described_form(model: Model, entity: Entity) -> dict[str, Any] | None:
    form = entity.public
    if form is None:
        return None
    limits = {"viewers": [], "editors": []}
    fields = [
        described_field(model, entity, field)
        | limits
        | ({"most": MOST_FILES if field.many else 1} if field.type == "file" else {})
        for name in form.fields
        if (field := entity.field(name)) is not None
    ]
    results = [entity.shown(name) for name in form.results]
    return form.model_dump(exclude_none=True, exclude={"fields", "limit"}) | {
        "name": entity.name,
        "fields": fields,
        "results": [described_field(model, entity, field) for field in results if field],
    }


def tells(entity: Entity) -> bool:
    doings = (doing for item in entity.automations for doing in item.do)
    notifying = any(doing.kind == "notify" for doing in doings)
    return entity.workflow is not None or entity.comments or notifying


def described_doing(model: Model, entity: Entity, doing: Doing) -> dict[str, Any]:
    values = []
    for given in doing.values:
        found = given.model_dump(exclude_none=True)
        if given.formula is not None:
            formula = read_formula(given.formula, Operands(model, entity))
            found["read"] = {"tree": formula.tree, "names": list(formula.names)}
            found["read"] |= {"given": list(formula.given), "result": formula.kind}
        values.append(found)
    return doing.model_dump(exclude={"values"}) | {"values": values}


def described_automation(model: Model, entity: Entity, item: Automation) -> dict[str, Any]:
    return {
        "name": item.name,
        "title": item.title,
        "on": item.on.model_dump(),
        "when": conditions_of(item.when),
        "do": [described_doing(model, entity, doing) for doing in item.do],
    }


def described_screen(item: View | Block) -> dict[str, Any]:
    return item.model_dump(exclude_none=True, exclude={"where"}) | {
        "where": conditions_of(item.where)
    }


def described_entity(model: Model, entity: Entity) -> dict[str, Any]:
    access = [
        {"roles": rule.roles, "allow": sorted(rule.rights), "own": rule.own}
        | {"unit": rule.unit, "person": rule.person}
        for rule in entity.access
    ]
    rules = [
        rule.model_dump(exclude_none=True, exclude={"when", "check"})
        | {"when": conditions_of(rule.when), "check": conditions_of(rule.check)}
        for rule in entity.rules
    ]
    return {
        "name": entity.name,
        "source": entity.source,
        "public": entity.public and entity.public.title,
        "title": entity.title,
        "label": entity.label_field,
        "part_of": entity.part_of,
        "parts": [part.name for part in model.parts(entity)],
        "linked": model.linked(entity),
        "fields": [described_field(model, entity, field) for field in entity.fields],
        "rules": rules,
        "access": access,
        "workflow": entity.workflow and described_flow(entity.workflow),
        "comments": entity.comments,
        "tells": tells(entity),
        "views": [described_screen(view) for view in entity.views],
        "tabs": [tab.model_dump() for tab in entity.tabs],
        "prints": [
            item.model_dump(exclude_none=True, exclude={"when"})
            | {"when": conditions_of(item.when), "names": printed_names(item)}
            for item in entity.prints
        ],
    }


def described_pages(home: list[Block], menu: list[MenuItem]) -> dict[str, Any]:
    return {
        "home": [described_screen(block) for block in home],
        "menu": [item.model_dump(exclude_none=True) for item in menu],
    }


def described(entities: list[Entity], preview: bool = False) -> list[dict[str, Any]]:
    model = Model(entities)
    found = [described_entity(model, entity) for entity in entities]
    if preview:
        for shown, entity in zip(found, entities, strict=True):
            shown["automations"] = [
                described_automation(model, entity, item) for item in entity.automations
            ]
            shown["form"] = described_form(model, entity)
    return found
