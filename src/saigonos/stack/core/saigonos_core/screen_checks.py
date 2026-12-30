# SPDX-License-Identifier: Apache-2.0
from collections.abc import Iterable, Iterator

from saigonos_core.conditions import DATE, DATETIME, Condition, Subject, condition_problem
from saigonos_core.entities import Entity, EntityField
from saigonos_core.expressions import NUMBER, FormulaError
from saigonos_core.modeling import Flaw, Model
from saigonos_core.screens import PRINTED, Block, MenuItem, Print, PrintBlock, Side, Sort, View

GROUPED = ("choice", "boolean", "reference", "person", "text", "integer", "date", "datetime")
UNSORTED = ("file", "multi_choice", "long_text")

NOT_PARENT = "Bảng con được nhập trong form của bảng cha nên không có {part} riêng."
PARTS = {"views": "màn hình", "tabs": "thẻ", "prints": "mẫu in"}
TWICE = '{part} "{name}" được khai báo hai lần.'
NO_FIELD = "Bảng {table} không có trường {name}."
FIELD_TWICE = "Trường {title} được chọn hai lần."
NOT_SORTED = "Không sắp xếp được theo trường {title}."
NOT_GROUPED = "Không gom nhóm được theo trường {title}."
NOT_BY_TIME = "Trường {title} không phải ngày nên không gom theo tuần, tháng hay năm được."
NOT_NUMBER = "Trường {title} không phải là số nên không tính được."
NOT_BOARD = "Các cột của bảng Kanban lấy từ trạng thái hoặc một trường chọn một."
NOT_COLOR = "Màu trên lịch lấy từ trạng thái hoặc một trường chọn một."
NOT_DAY = "Trường {title} phải là ngày hoặc ngày giờ."
NOT_SAME = "Lúc bắt đầu và lúc kết thúc phải cùng là ngày hoặc cùng là ngày giờ."
NOT_LABEL = "Trường {title} không dùng làm tên của dòng được."
NOT_FILE = "Ảnh của lưới ảnh lấy từ một trường file."
OWN_VALUE = "Bộ lọc của màn hình chỉ so sánh trường của bảng này với một giá trị."
PART_TWICE = "Phần này đã nằm trong một thẻ khác."
NO_PART = {
    "lines": "Bảng này không có bảng con.",
    "comments": "Bảng này chưa bật phần trao đổi.",
    "steps": "Bảng này không có quy trình.",
}
NO_LINES = "Bảng {name} không phải bảng con của bảng này."
NOT_READ = "Phần trong ngoặc nhọn phải là tên một trường. Ví dụ: {so} hoặc {phong.ten}."
NOT_MOMENT = "Trường {title} không phải là ngày giờ nên không thêm :ngay được."
NOT_AMOUNT = "Trường {title} không phải là số nên không viết bằng chữ được."
NO_TABLE = "Không có bảng {name}."
PART_TABLE = "Bảng {title} là bảng con nên không mở riêng được."
NO_VIEW = "Bảng {title} không có màn hình {name}."
NOT_LISTED = "Khối danh sách chỉ lấy được từ màn hình kiểu danh sách."
ITEM_TWICE = "Mục này đã có trên menu."
NO_FLOW = "Ứng dụng chưa có quy trình nào nên không có trang này."
NO_HOME = "Ứng dụng chưa có trang chủ."

Path = tuple[str | int, ...]


def flaw(path: Path, text: str) -> Flaw:
    return Flaw("screen", path, text)


class Screens:
    def __init__(self, model: Model, entity: Entity) -> None:
        self.model = model
        self.entity = entity

    def kind(self, field: EntityField) -> str:
        try:
            return self.model.kind(self.entity, field)
        except FormulaError:
            return NUMBER

    def subject(self, name: str) -> Subject | None:
        field = self.entity.shown(name)
        if field is None:
            return None
        choices = tuple(choice.value for choice in field.choices or [])
        return Subject(self.kind(field), field.title, choices, field.entity)

    def missing(self, name: str) -> str:
        return NO_FIELD.format(table=self.entity.title, name=name)

    def names(self, names: Iterable[str], path: Path) -> Iterator[Flaw]:
        seen = set()
        for index, name in enumerate(names):
            field = self.entity.shown(name)
            if field is None:
                yield flaw((*path, index), self.missing(name))
            elif name in seen:
                yield flaw((*path, index), FIELD_TWICE.format(title=field.title))
            seen.add(name)

    def conditions(self, conditions: list[Condition], path: Path) -> Iterator[Flaw]:
        for index, condition in enumerate(conditions):
            if condition.other is not None or "." in condition.field:
                yield flaw((*path, index), OWN_VALUE)
                continue
            text = condition_problem(condition, self.subject, periods=True)
            if text:
                yield flaw((*path, index), text)

    def sorts(self, sorts: list[Sort], path: Path) -> Iterator[Flaw]:
        for index, sort in enumerate(sorts):
            field = self.entity.shown(sort.field)
            if field is None:
                yield flaw((*path, index, "field"), self.missing(sort.field))
            elif field.type in UNSORTED or field.many:
                yield flaw((*path, index, "field"), NOT_SORTED.format(title=field.title))

    def side(self, side: Side | None, path: Path) -> Iterator[Flaw]:
        if side is None:
            return
        field = self.entity.shown(side.field)
        if field is None:
            yield flaw((*path, "field"), self.missing(side.field))
            return
        kind = self.kind(field) if field.computed else field.type
        if kind not in GROUPED or field.many:
            yield flaw((*path, "field"), NOT_GROUPED.format(title=field.title))
        elif side.each is not None and kind not in (DATE, DATETIME):
            yield flaw((*path, "each"), NOT_BY_TIME.format(title=field.title))

    def number(self, name: str | None, path: Path) -> Iterator[Flaw]:
        if name is None:
            return
        field = self.entity.shown(name)
        if field is None:
            yield flaw(path, self.missing(name))
        elif self.kind(field) != NUMBER:
            yield flaw(path, NOT_NUMBER.format(title=field.title))

    def day(self, name: str | None, path: Path) -> Iterator[Flaw]:
        if name is None:
            return
        field = self.entity.shown(name)
        if field is None:
            yield flaw(path, self.missing(name))
        elif self.kind(field) not in (DATE, DATETIME):
            yield flaw(path, NOT_DAY.format(title=field.title))

    def label(self, name: str | None, path: Path) -> Iterator[Flaw]:
        if name is None:
            return
        field = self.entity.shown(name)
        if field is None:
            yield flaw(path, self.missing(name))
        elif field.type == "file":
            yield flaw(path, NOT_LABEL.format(title=field.title))

    def view(self, view: View, path: Path) -> Iterator[Flaw]:
        yield from self.label(view.label, (*path, "label"))
        yield from self.names(view.columns, (*path, "columns"))
        yield from self.conditions(view.where, (*path, "where"))
        yield from self.sorts(view.sort, (*path, "sort"))
        yield from self.side(view.by, (*path, "by"))
        yield from self.side(view.split, (*path, "split"))
        yield from self.number(view.field, (*path, "field"))
        yield from self.names(view.totals, (*path, "totals"))
        for index, name in enumerate(view.totals):
            if self.entity.shown(name) is not None:
                yield from self.number(name, (*path, "totals", index))
        yield from self.day(view.date, (*path, "date"))
        yield from self.day(view.until, (*path, "until"))
        found = [self.entity.shown(name or "") for name in (view.date, view.until)]
        kinds = [field and self.kind(field) for field in found]
        if None not in kinds and kinds[0] != kinds[1]:
            yield flaw((*path, "until"), NOT_SAME)
        if view.kind in ("board", "calendar") and view.by is not None:
            field = self.entity.shown(view.by.field)
            if field is not None and field.type != "choice":
                text = NOT_BOARD if view.kind == "board" else NOT_COLOR
                yield flaw((*path, "by", "field"), text)
        if view.image is not None:
            field = self.entity.field(view.image)
            if field is None or field.type != "file":
                yield flaw((*path, "image"), NOT_FILE)

    def tabs(self, path: Path) -> Iterator[Flaw]:
        parts = bool(self.model.parts(self.entity))
        kept = {"lines": parts, "comments": self.entity.comments}
        kept["steps"] = self.entity.workflow is not None
        seen = set()
        for place, tab in enumerate(self.entity.tabs):
            for index, part in enumerate(tab.parts):
                where = (*path, place, "parts", index)
                if part in seen:
                    yield flaw(where, PART_TWICE)
                elif not kept.get(part, True):
                    yield flaw(where, NO_PART[part])
                seen.add(part)

    def text(self, text: str | None, path: Path) -> Iterator[Flaw]:
        if text is None:
            return
        rest = PRINTED.sub("", text)
        if "{" in rest or "}" in rest:
            yield flaw(path, NOT_READ)
        for name, spelled in PRINTED.findall(text):
            shown = self.entity.shown(name)
            place = (self.entity, shown) if shown else self.model.place(self.entity, name)
            if place is None:
                yield flaw(path, self.missing(name))
            elif spelled == "chu" and self.model.kind(*place) != NUMBER:
                yield flaw(path, NOT_AMOUNT.format(title=place[1].title))
            elif spelled == "ngay" and self.model.kind(*place) != DATETIME:
                yield flaw(path, NOT_MOMENT.format(title=place[1].title))

    def block(self, block: PrintBlock, path: Path) -> Iterator[Flaw]:
        for part in ("text", "sub", "over", "agency", "number", "place"):
            yield from self.text(getattr(block, part), (*path, part))
        yield from self.day(block.date, (*path, "date"))
        for index, receiver in enumerate(block.receivers):
            yield from self.text(receiver, (*path, "receivers", index))
        for index, sign in enumerate(block.signs):
            for part in ("title", "note", "name"):
                yield from self.text(getattr(sign, part), (*path, "signs", index, part))
        if block.kind == "steps" and self.entity.workflow is None:
            yield flaw((*path, "kind"), NO_PART["steps"])
        if block.table is not None:
            part = self.model.entities.get(block.table)
            if part is None or part.part_of != self.entity.name:
                yield flaw((*path, "table"), NO_LINES.format(name=block.table))
            else:
                yield from Screens(self.model, part).names(block.columns, (*path, "columns"))

    def printed(self, item: Print, path: Path) -> Iterator[Flaw]:
        yield from self.conditions(item.when, (*path, "when"))
        for index, block in enumerate(item.blocks):
            yield from self.block(block, (*path, "blocks", index))

    def flaws(self, path: Path) -> Iterator[Flaw]:
        for part, title in PARTS.items():
            if self.entity.part_of is not None and getattr(self.entity, part):
                yield flaw((*path, part), NOT_PARENT.format(part=title))
                return
        for part, title in (("views", "Màn hình"), ("prints", "Mẫu in")):
            names = [item.name for item in getattr(self.entity, part)]
            for index, name in enumerate(names):
                if name in names[:index]:
                    text = TWICE.format(part=title, name=name)
                    yield flaw((*path, part, index, "name"), text)
        for index, view in enumerate(self.entity.views):
            yield from self.view(view, (*path, "views", index))
        yield from self.tabs((*path, "tabs"))
        for index, item in enumerate(self.entity.prints):
            yield from self.printed(item, (*path, "prints", index))


def screens_flaws(entities: list[Entity]) -> list[Flaw]:
    model = Model(entities)
    return [
        found
        for index, entity in enumerate(entities)
        for found in Screens(model, entity).flaws((index,))
    ]


def opened(model: Model, item: Block | MenuItem, path: Path) -> Iterator[Flaw]:
    if item.table is None:
        return
    entity = model.entities.get(item.table)
    if entity is None:
        yield flaw((*path, "table"), NO_TABLE.format(name=item.table))
        return
    if entity.part_of is not None and (isinstance(item, MenuItem) or item.kind == "list"):
        yield flaw((*path, "table"), PART_TABLE.format(title=entity.title))
    if item.view is not None:
        view = next((view for view in entity.views if view.name == item.view), None)
        if view is None:
            text = NO_VIEW.format(title=entity.title, name=item.view)
            yield flaw((*path, "view"), text)
        elif isinstance(item, Block) and item.kind == "list" and view.kind != "list":
            yield flaw((*path, "view"), NOT_LISTED)


def home_flaws(blocks: list[Block], entities: list[Entity]) -> Iterator[Flaw]:
    model = Model(entities)
    for index, block in enumerate(blocks):
        yield from opened(model, block, (index,))
        entity = model.entities.get(block.table or "")
        if entity is None:
            continue
        screens = Screens(model, entity)
        yield from screens.conditions(block.where, (index, "where"))
        yield from screens.number(block.field, (index, "field"))
        yield from screens.side(block.by, (index, "by"))
        yield from screens.side(block.split, (index, "split"))
        yield from screens.day(block.date, (index, "date"))


def menu_flaws(items: list[MenuItem], entities: list[Entity], home: bool) -> Iterator[Flaw]:
    model = Model(entities)
    flowing = any(entity.workflow is not None for entity in entities)
    seen = set()
    for index, item in enumerate(items):
        yield from opened(model, item, (index,))
        key = (item.show, item.table, item.view)
        if key in seen:
            yield flaw((index,), ITEM_TWICE)
        seen.add(key)
        if item.show in ("waiting", "watch") and not flowing:
            yield flaw((index, "show"), NO_FLOW)
        if item.show == "home" and not home:
            yield flaw((index, "show"), NO_HOME)
