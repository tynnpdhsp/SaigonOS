# SPDX-License-Identifier: Apache-2.0
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, NamedTuple

NUMBER, TEXT, DATE, DATETIME, TIME, BOOLEAN, PERSON, PEOPLE = (
    "number",
    "text",
    "date",
    "datetime",
    "time",
    "boolean",
    "person",
    "people",
)
NAMED = "_name"
KINDS = {
    NUMBER: "số",
    TEXT: "chữ",
    DATE: "ngày",
    DATETIME: "ngày giờ",
    TIME: "giờ",
    BOOLEAN: "có hoặc không",
    PERSON: "người",
    PEOPLE: "nhiều người",
    "link": "liên kết",
    "links": "liên kết nhiều dòng",
    "list": "nhiều lựa chọn",
    "file": "file",
}
MOMENTS = (DATE, DATETIME)
LONGEST = 1000
DEEPEST = 30
TOKEN = re.compile(
    r"\s*(?:(?P<number>[0-9]+(?:\.[0-9]+)?)"
    r'|(?P<text>"(?:[^"]|"")*")'
    r"|(?P<name>[a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)?)"
    r"|(?P<unknown>\[[^\]]*\])"
    r"|(?P<function>[A-Z]+)"
    r"|(?P<sign><=|>=|<>|[-+*/&=<>(),;]))"
)
COMPARED = ("=", "<>", "<", "<=", ">", ">=")
CONSTANTS = {"TRUE": True, "FALSE": False}


class FormulaError(ValueError):
    pass


class Operand(NamedTuple):
    kind: str
    titles: tuple[tuple[str, str], ...] = ()


Operands = Mapping[str, Operand]
Node = dict[str, Any]


@dataclass(frozen=True)
class Formula:
    kind: str
    tree: Node
    names: tuple[str, ...]
    given: tuple[str, ...]


@dataclass
class Reader:
    text: str
    operands: Operands
    tokens: list[tuple[str, str]] = field(default_factory=list)
    at: int = 0
    depth: int = 0
    names: list[str] = field(default_factory=list)
    tested: set[str] = field(default_factory=set)

    def split(self) -> None:
        position = 0
        text = self.text.rstrip()
        while position < len(text):
            found = TOKEN.match(text, position)
            if found is None:
                rest = text[position:].lstrip()
                raise FormulaError(f'Không hiểu "{rest[:12]}" trong công thức.')
            self.tokens.append((found.lastgroup or "", found[found.lastgroup or 0]))
            position = found.end()

    def peek(self) -> tuple[str, str]:
        return self.tokens[self.at] if self.at < len(self.tokens) else ("end", "")

    def take(self) -> tuple[str, str]:
        token = self.peek()
        self.at += 1
        return token

    def expect(self, sign: str, message: str) -> None:
        if self.take() != ("sign", sign):
            raise FormulaError(message)

    def chain(
        self, signs: tuple[str, ...], inner: Callable[[], tuple[str, Node]], once: bool = False
    ) -> tuple[str, Node]:
        kind, node = inner()
        while self.peek()[0] == "sign" and self.peek()[1] in signs:
            sign = self.take()[1]
            other, right = inner()
            kind = combined(sign, kind, node, other, right, self.operands)
            node = {"op": sign, "args": [node, right]}
            if once and self.peek()[0] == "sign" and self.peek()[1] in signs:
                raise FormulaError("Mỗi lần chỉ so sánh hai giá trị. Hãy dùng AND để nối.")
        return kind, node

    def comparison(self) -> tuple[str, Node]:
        self.depth += 1
        if self.depth > DEEPEST:
            raise FormulaError("Công thức có quá nhiều lớp ngoặc.")
        found = self.chain(COMPARED, self.joined, once=True)
        self.depth -= 1
        return found

    def joined(self) -> tuple[str, Node]:
        return self.chain(("&",), self.added)

    def added(self) -> tuple[str, Node]:
        return self.chain(("+", "-"), self.multiplied)

    def multiplied(self) -> tuple[str, Node]:
        return self.chain(("*", "/"), self.signed)

    def signed(self) -> tuple[str, Node]:
        if self.peek() == ("sign", "-"):
            self.take()
            kind, node = self.signed()
            need(kind, NUMBER, "Dấu trừ")
            return NUMBER, {"op": "neg", "args": [node]}
        return self.single()

    def single(self) -> tuple[str, Node]:
        group, value = self.take()
        if group == "number":
            return NUMBER, {"number": float(value) if "." in value else int(value)}
        if group == "text":
            return TEXT, {"text": value[1:-1].replace('""', '"')}
        if group == "unknown":
            raise FormulaError(f"Không có trường {value}.")
        if group == "name":
            return self.operand(value)
        if group == "function":
            return self.function(value)
        if (group, value) == ("sign", "("):
            found = self.comparison()
            self.expect(")", "Công thức thiếu dấu đóng ngoặc.")
            return found
        raise FormulaError(
            f'Công thức bị thừa hoặc sai chỗ dấu "{value}".'
            if value
            else "Công thức chưa viết xong."
        )

    def operand(self, name: str) -> tuple[str, Node]:
        found = self.operands.get(name)
        if found is None:
            raise FormulaError(f"Không dùng được trường {name} trong công thức này.")
        if name not in self.names:
            self.names.append(name)
        node: Node = {"field": name, "kind": found.kind}
        if found.titles:
            node["titles"] = dict(found.titles)
        return found.kind, node

    def function(self, name: str) -> tuple[str, Node]:
        if name in CONSTANTS:
            return BOOLEAN, {"boolean": CONSTANTS[name]}
        rule = FUNCTIONS.get(name)
        if rule is None:
            raise FormulaError(f"Không có hàm {name}. Các hàm dùng được: {', '.join(FUNCTIONS)}.")
        self.expect("(", f"Sau tên hàm {name} phải có dấu mở ngoặc.")
        kinds, nodes = [], []
        if self.peek() != ("sign", ")"):
            while True:
                kind, node = self.comparison()
                kinds.append(kind)
                nodes.append(node)
                if self.peek()[1] not in (",", ";") or self.peek()[0] != "sign":
                    break
                self.take()
        self.expect(")", f"Hàm {name} thiếu dấu đóng ngoặc.")
        kind = rule(name, kinds, nodes)
        if name == "EMPTY":
            self.tested.add(nodes[0]["field"])
        return kind, {"call": name, "args": nodes}


def need(kind: str, wanted: str, place: str) -> None:
    if kind != wanted:
        raise FormulaError(f"{place} cần giá trị là {KINDS[wanted]}, không phải {KINDS[kind]}.")


def titles_of(node: Node) -> dict[str, str]:
    return node.get("titles") or {}


def pick_choice(node: Node, literal: Node) -> None:
    titles = titles_of(node)
    if not titles or "text" not in literal:
        return
    wanted = literal["text"]
    found = next((value for value, title in titles.items() if wanted in (value, title)), None)
    if found is None:
        raise FormulaError(f'Không có lựa chọn "{wanted}".')
    literal["text"] = found


def combined(
    sign: str, left: str, first: Node, right: str, second: Node, operands: Operands
) -> str:
    if sign == "&":
        joinable(left, right)
        return TEXT
    if sign in COMPARED:
        if left != right:
            raise FormulaError(f"Không so sánh được {KINDS[left]} với {KINDS[right]}.")
        if left == BOOLEAN and sign not in ("=", "<>"):
            raise FormulaError("Giá trị có hoặc không chỉ so sánh được bằng dấu = và <>.")
        pick_choice(first, second)
        pick_choice(second, first)
        return BOOLEAN
    if sign in ("+", "-") and left in MOMENTS and right == NUMBER:
        return left
    if sign == "-" and left == right == DATE:
        return NUMBER
    if sign == "-" and left in MOMENTS and right in MOMENTS:
        raise FormulaError("Hãy dùng hàm DAYS hoặc HOURS để tính khoảng cách giữa hai thời điểm.")
    need(left, NUMBER, f'Phép "{sign}"')
    need(right, NUMBER, f'Phép "{sign}"')
    return NUMBER


def counted(name: str, kinds: list[str], least: int, most: int | None) -> None:
    if len(kinds) < least or (most is not None and len(kinds) > most):
        wanted = str(least) if most == least else f"từ {least} giá trị trở lên"
        if most is not None and most != least:
            wanted = f"{least} đến {most}"
        raise FormulaError(f"Hàm {name} cần {wanted}{'' if 'giá trị' in wanted else ' giá trị'}.")


Rule = Callable[[str, list[str], list[Node]], str]


def takes(kind: str, result: str, least: int, most: int | None) -> Rule:
    def rule(name: str, kinds: list[str], nodes: list[Node]) -> str:
        counted(name, kinds, least, most)
        for found in kinds:
            need(found, kind, f"Hàm {name}")
        return result

    return rule


def choose(name: str, kinds: list[str], nodes: list[Node]) -> str:
    counted(name, kinds, 3, 3)
    need(kinds[0], BOOLEAN, "Điều kiện của hàm IF")
    if kinds[1] != kinds[2]:
        raise FormulaError(
            f"Hai kết quả của hàm IF phải cùng loại, không thể vừa là {KINDS[kinds[1]]} "
            f"vừa là {KINDS[kinds[2]]}."
        )
    return kinds[1]


def rounds(name: str, kinds: list[str], nodes: list[Node]) -> str:
    counted(name, kinds, 1, 2)
    for kind in kinds:
        need(kind, NUMBER, "Hàm ROUND")
    if len(nodes) == 2 and not (type(nodes[1].get("number")) is int and nodes[1]["number"] <= 10):
        raise FormulaError("Số chữ số thập phân của hàm ROUND phải là một số từ 0 đến 10.")
    return NUMBER


def apart(name: str, kinds: list[str], nodes: list[Node]) -> str:
    counted(name, kinds, 2, 2)
    allowed = MOMENTS if name == "DAYS" else (DATETIME, TIME)
    if kinds[0] != kinds[1] or kinds[0] not in allowed:
        wanted = "ngày hoặc ngày giờ" if name == "DAYS" else "ngày giờ hoặc giờ"
        raise FormulaError(f"Hàm {name} cần hai giá trị cùng loại {wanted}.")
    return NUMBER


def part(name: str, kinds: list[str], nodes: list[Node]) -> str:
    counted(name, kinds, 1, 1)
    if kinds[0] not in MOMENTS:
        raise FormulaError(f"Hàm {name} cần một ngày, không phải {KINDS[kinds[0]]}.")
    return NUMBER


def joinable(*kinds: str) -> None:
    for kind in kinds:
        if kind not in (NUMBER, TEXT, DATE, DATETIME, TIME, BOOLEAN, PERSON, PEOPLE):
            raise FormulaError(
                f"Không ghép được trường {KINDS[kind]} vào chữ. Với trường liên kết, hãy dùng một "
                "trường của bảng được liên kết, ví dụ phong.ten."
            )


def joins(name: str, kinds: list[str], nodes: list[Node]) -> str:
    counted(name, kinds, 1, None)
    joinable(*kinds)
    return TEXT


def blank(name: str, kinds: list[str], nodes: list[Node]) -> str:
    counted(name, kinds, 1, 1)
    if "field" not in nodes[0]:
        raise FormulaError("Hàm EMPTY cần một trường.")
    return BOOLEAN


FUNCTIONS: dict[str, Rule] = {
    "IF": choose,
    "AND": takes(BOOLEAN, BOOLEAN, 2, None),
    "OR": takes(BOOLEAN, BOOLEAN, 2, None),
    "NOT": takes(BOOLEAN, BOOLEAN, 1, 1),
    "EMPTY": blank,
    "ROUND": rounds,
    "ABS": takes(NUMBER, NUMBER, 1, 1),
    "MIN": takes(NUMBER, NUMBER, 2, None),
    "MAX": takes(NUMBER, NUMBER, 2, None),
    "DAYS": apart,
    "HOURS": apart,
    "YEAR": part,
    "MONTH": part,
    "DAY": part,
    "CONCAT": joins,
}


def read_formula(text: str, operands: Operands) -> Formula:
    if len(text) > LONGEST:
        raise FormulaError(f"Công thức dài tối đa {LONGEST} ký tự.")
    reader = Reader(text, operands)
    reader.split()
    kind, tree = reader.comparison()
    group, value = reader.peek()
    if group != "end":
        raise FormulaError(f'Công thức bị thừa từ "{value}" trở đi.')
    if not reader.names:
        raise FormulaError("Công thức cần dùng ít nhất một trường.")
    given = tuple(name for name in reader.names if name not in reader.tested)
    return Formula(kind, tree, tuple(reader.names), given)


Column = Callable[[str], str]
ZONE = '"Zone"'
SHOWN = {
    DATE: "to_char({0}, 'DD/MM/YYYY')",
    DATETIME: f"to_char({{0}} AT TIME ZONE {ZONE}, 'DD/MM/YYYY HH24:MI')",
    TIME: "to_char({0}, 'HH24:MI')",
    NUMBER: "trim_scale({0})::text",
    BOOLEAN: "CASE WHEN {0} THEN 'Có' WHEN NOT {0} THEN 'Không' END",
}


def quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


class Writer:
    def __init__(self, column: Column) -> None:
        self.column = column

    def raw(self, node: Node) -> str:
        return self.column(node["field"]) if "field" in node else self.write(node)

    def shown(self, node: Node) -> str:
        titles = titles_of(node)
        if titles:
            column = self.raw(node)
            cases = " ".join(
                f"WHEN {quote(key)} THEN {quote(title)}" for key, title in titles.items()
            )
            return f"CASE {column} {cases} END"
        kind = kind_of(node)
        if kind in (PERSON, PEOPLE):
            return self.column(f"{node['field']}{NAMED}")
        return self.raw(node) if kind == TEXT else SHOWN[kind].format(self.raw(node))

    def write(self, node: Node) -> str:
        if "number" in node:
            return str(node["number"])
        if "text" in node:
            return quote(node["text"])
        if "boolean" in node:
            return "true" if node["boolean"] else "false"
        if "field" in node:
            column = self.column(node["field"])
            if node["kind"] == NUMBER:
                return f"coalesce({column}, 0)"
            if node["kind"] == BOOLEAN:
                return f"coalesce({column}, false)"
            return column
        if "op" in node:
            return self.operation(node["op"], node["args"])
        return self.call(node["call"], node["args"])

    def operation(self, sign: str, args: list[Node]) -> str:
        if sign == "neg":
            return f"(-{self.write(args[0])})"
        left, right = args
        if sign == "&":
            return f"concat({self.shown(left)}, {self.shown(right)})"
        first, second = self.write(left), self.write(right)
        if sign in COMPARED:
            if kind_of(left) == TEXT:
                first, second = f"coalesce({first}, '')", f"coalesce({second}, '')"
            return f"coalesce({first} {sign} {second}, false)"
        if sign == "/":
            return f"({first} / nullif({second}, 0)::numeric)"
        if kind_of(left) == DATE and kind_of(right) == NUMBER:
            return f"({first} {sign} round({second})::integer)"
        if kind_of(left) == DATETIME:
            return f"({first} {sign} {second} * interval '1 day')"
        return f"({first} {sign} {second})"

    def call(self, name: str, args: list[Node]) -> str:
        if name == "EMPTY":
            return f"({self.raw(args[0])} IS NULL)"
        if name == "CONCAT":
            return f"concat({', '.join(self.shown(item) for item in args)})"
        if name in ("MIN", "MAX"):
            function = "least" if name == "MIN" else "greatest"
            return f"{function}({', '.join(self.raw(item) for item in args)})"
        values = [self.write(item) for item in args]
        if name in ("AND", "OR"):
            return f"({f' {name} '.join(values)})"
        if name == "NOT":
            return f"(NOT {values[0]})"
        if name == "IF":
            return f"(CASE WHEN {values[0]} THEN {values[1]} ELSE {values[2]} END)"
        if name == "ROUND":
            return f"round({values[0]}::numeric, {values[1] if len(values) > 1 else 0})"
        if name == "ABS":
            return f"abs({values[0]})"
        if name == "DAYS":
            return f"({self.day(args[0])} - {self.day(args[1])})"
        if name == "HOURS":
            return f"round(extract(epoch FROM {values[0]} - {values[1]}) / 3600, 2)"
        return f"extract({name.lower()} FROM {self.day(args[0])})::integer"

    def day(self, node: Node) -> str:
        value = self.write(node)
        return f"({value} AT TIME ZONE {ZONE})::date" if kind_of(node) == DATETIME else value


def kind_of(node: Node) -> str:
    for kind in (NUMBER, TEXT, BOOLEAN):
        if kind in node:
            return kind
    if "field" in node:
        return node["kind"]
    if "op" in node:
        return operation_kind(node["op"], node["args"])
    name = node["call"]
    if name == "IF":
        return kind_of(node["args"][1])
    if name in ("AND", "OR", "NOT", "EMPTY"):
        return BOOLEAN
    return TEXT if name == "CONCAT" else NUMBER


def operation_kind(sign: str, args: list[Node]) -> str:
    if sign == "&":
        return TEXT
    if sign in COMPARED:
        return BOOLEAN
    first = kind_of(args[0])
    if sign in ("+", "-") and first in MOMENTS and kind_of(args[1]) == NUMBER:
        return first
    return NUMBER


def formula_sql(formula: Formula, column: Column, decimals: int | None) -> str:
    writer = Writer(column)
    value = writer.write(formula.tree)
    if formula.kind == TEXT:
        return f"nullif(btrim({value}), '')"
    if formula.kind == NUMBER and decimals is not None:
        value = f"round(({value})::numeric, {decimals})"
    if formula.kind in (NUMBER, BOOLEAN) and formula.given:
        blank_row = " AND ".join(f"{column(name)} IS NULL" for name in formula.given)
        return f"CASE WHEN {blank_row} THEN NULL ELSE {value} END"
    return value
