# SPDX-License-Identifier: Apache-2.0
from typing import NamedTuple
from xml.sax.saxutils import escape, quoteattr

from saigonos_core.entities import Entity
from saigonos_core.steps import PROPERTY, TOPIC
from saigonos_core.workflows import Action, State, Workflow

NAMESPACES = {
    "bpmn": "http://www.omg.org/spec/BPMN/20100524/MODEL",
    "bpmndi": "http://www.omg.org/spec/BPMN/20100524/DI",
    "dc": "http://www.omg.org/spec/DD/20100524/DC",
    "di": "http://www.omg.org/spec/DD/20100524/DI",
    "xsi": "http://www.w3.org/2001/XMLSchema-instance",
    "operaton": "http://operaton.org/schema/1.0/bpmn",
}
HISTORY = "P180D"
START = "bat_dau"
TARGET = "target"
TASK = (130, 80)
GATEWAY = (50, 50)
EVENT = (36, 36)
ACROSS = 320
DOWN = 260
LEFT, TOP = 220, 140
NOTICE = "Báo hạn xử lý"


class Box(NamedTuple):
    x: int
    y: int
    width: int
    height: int

    @property
    def center(self) -> int:
        return self.x + self.width // 2

    @property
    def middle(self) -> int:
        return self.y + self.height // 2


Points = list[tuple[int, int]]


def process_key(schema: str, entity: str) -> str:
    return f"{schema}.flow_{entity}"


def element_of(state: str) -> str:
    return f"s_{state}"


def columns_of(flow: Workflow) -> dict[str, int]:
    forward = [action for action in flow.actions if not action.side]
    found: dict[str, int] = {}

    def place(name: str, depth: int, passed: tuple[str, ...]) -> None:
        if name in passed or found.get(name, -1) >= depth:
            return
        found[name] = depth
        for action in forward:
            if name in action.start:
                place(action.to, depth + 1, (*passed, name))

    place(flow.first.name, 0, ())
    for state in flow.states:
        if state.name not in found:
            before = [name for item in flow.actions if item.to == state.name for name in item.start]
            known = [found[name] for name in before if name in found]
            found[state.name] = known[0] + 1 if known else 0
    return found


def main_line(flow: Workflow, columns: dict[str, int]) -> list[str]:
    names = [flow.first.name]
    while True:
        ahead = [
            action
            for action in flow.actions
            if not action.side
            and action.style != "danger"
            and names[-1] in action.start
            and action.to not in names
        ]
        near = [action for action in ahead if columns[action.to] == columns[names[-1]] + 1]
        if not ahead:
            return names
        names.append((near or ahead)[0].to)


class Drawing:
    def __init__(self, schema: str, app: str, entity: Entity, flow: Workflow) -> None:
        self.schema = schema
        self.app = app
        self.entity = entity
        self.flow = flow
        self.boxes: dict[str, Box] = {}
        self.edges: dict[str, Points] = {}
        self.elements: list[str] = []
        self.places = self.arranged()
        self.lanes = 0

    def arranged(self) -> dict[str, tuple[int, int]]:
        columns = columns_of(self.flow)
        main = main_line(self.flow, columns)
        taken: set[tuple[int, int]] = set()
        found = {}
        for state in sorted(self.flow.states, key=lambda item: item.name not in main):
            row = 0 if state.name in main else 1
            while (columns[state.name], row) in taken:
                row += 1
            taken.add((columns[state.name], row))
            found[state.name] = (columns[state.name], row)
        return found

    def box(self, name: str, x: int, y: int, size: tuple[int, int]) -> Box:
        self.boxes[name] = Box(x, y, *size)
        return self.boxes[name]

    def outgoing(self, state: State) -> list[Action]:
        return [action for action in self.flow.actions if state.name in action.start]

    def targets(self, state: State) -> dict[str, str]:
        titles: dict[str, list[str]] = {}
        for action in self.outgoing(state):
            titles.setdefault(action.to, []).append(action.title)
        return {name: ", ".join(dict.fromkeys(found)) for name, found in titles.items()}

    def connect(self, name: str, source: str, target: str, title: str = "", when: str = "") -> None:
        shown = f" name={quoteattr(title)}" if title else ""
        head = f"<bpmn:sequenceFlow id={quoteattr(name)}{shown} "
        head += f"sourceRef={quoteattr(source)} targetRef={quoteattr(target)}"
        if when:
            rule = f"${{{TARGET} == '{when}'}}"
            body = f'<bpmn:conditionExpression xsi:type="bpmn:tFormalExpression">{escape(rule)}'
            head += f">{body}</bpmn:conditionExpression></bpmn:sequenceFlow>"
        else:
            head += " />"
        self.elements.append(head)
        self.edges[name] = self.route(self.boxes[source], self.boxes[target])

    def route(self, source: Box, target: Box) -> Points:
        end = source.x + source.width
        if target.x > end and source.middle == target.middle and target.x - end <= ACROSS:
            return [(end, source.middle), (target.x, target.middle)]
        if target.x > end and target.middle > source.middle:
            return [
                (source.center, source.y + source.height),
                (source.center, target.middle),
                (target.x, target.middle),
            ]
        if target.center == source.center and target.y > source.y:
            return [(source.center, source.y + source.height), (target.center, target.y)]
        self.lanes += 1
        lane = min(source.y, target.y) - 24 - 12 * (self.lanes % 6)
        over = [(source.center, lane), (target.center, lane)]
        return [(source.center, source.y), *over, (target.center, target.y)]

    def draw(self) -> str:
        states = self.flow.states
        first = element_of(self.flow.first.name)
        for state in states:
            column, row = self.places[state.name]
            x, y = LEFT + column * ACROSS, TOP + row * DOWN
            if self.flow.ends(state):
                self.box(element_of(state.name), x + 47, y + 22, EVENT)
            else:
                self.box(element_of(state.name), x, y, TASK)
        start = self.boxes[first]
        self.box(START, start.x - 100, start.middle - 18, EVENT)
        self.elements.append(f'<bpmn:startEvent id="{START}" name="Thêm dòng" />')
        self.connect(f"f_{START}", START, first)
        for state in states:
            name = element_of(state.name)
            if self.flow.ends(state):
                self.elements.append(f"<bpmn:endEvent id={quoteattr(name)} {self.named(state)} />")
                continue
            self.elements.append(f"<bpmn:userTask id={quoteattr(name)} {self.named(state)} />")
        for state in states:
            if not self.flow.ends(state):
                self.leave(state)
                self.watch(state)
        return self.document()

    @staticmethod
    def named(state: State) -> str:
        return f"name={quoteattr(state.title)}"

    def leave(self, state: State) -> None:
        source, targets = element_of(state.name), self.targets(state)
        if len(targets) == 1:
            [(target, title)] = targets.items()
            self.connect(f"f_{state.name}_{target}", source, element_of(target), title)
            return
        box = self.boxes[source]
        gateway = f"g_{state.name}"
        self.box(gateway, box.x + box.width + 45, box.middle - 25, GATEWAY)
        self.elements.append(f"<bpmn:exclusiveGateway id={quoteattr(gateway)} />")
        self.connect(f"f_{state.name}", source, gateway)
        for target, title in targets.items():
            self.connect(
                f"f_{state.name}_{target}", gateway, element_of(target), title, when=target
            )

    def watch(self, state: State) -> None:
        if state.deadline is None:
            return
        box, work = self.boxes[element_of(state.name)], f"w_{state.name}"
        timers = [("late", box.x + 88, "Hết hạn")]
        if state.deadline.remind is not None:
            timers.insert(0, ("remind", box.x + 12, "Sắp hết hạn"))
        self.box(work, box.x + 15, box.y + box.height + 60, (100, 60))
        function = f"{self.schema}.due_{self.entity.name}"
        self.elements.append(
            f"<bpmn:serviceTask id={quoteattr(work)} name={quoteattr(NOTICE)} "
            f'operaton:type="external" operaton:topic="{TOPIC}"><bpmn:extensionElements>'
            f'<operaton:properties><operaton:property name="{PROPERTY}" '
            f"value={quoteattr(function)} /></operaton:properties></bpmn:extensionElements>"
            "</bpmn:serviceTask>"
        )
        for kind, x, title in timers:
            timer = f"{kind}_{state.name}"
            self.box(timer, x, box.y + box.height - 18, EVENT)
            moment = "${due_at}" if kind == "late" else "${remind_at}"
            self.elements.append(
                f"<bpmn:boundaryEvent id={quoteattr(timer)} name={quoteattr(title)} "
                f'attachedToRef={quoteattr(element_of(state.name))} cancelActivity="false">'
                '<bpmn:timerEventDefinition><bpmn:timeDate xsi:type="bpmn:tFormalExpression">'
                f"{moment}</bpmn:timeDate></bpmn:timerEventDefinition></bpmn:boundaryEvent>"
            )
            self.connect(f"f_{timer}", timer, work)
            target = self.boxes[work]
            bottom = box.y + box.height + 18
            self.edges[f"f_{timer}"] = [(x + 18, bottom), (x + 18, target.y)]
        end = f"e_{state.name}"
        self.box(end, box.x + 160, box.y + box.height + 72, EVENT)
        self.elements.append(f"<bpmn:endEvent id={quoteattr(end)} />")
        self.connect(f"f_{end}", work, end)

    def document(self) -> str:
        key = process_key(self.schema, self.entity.name)
        spaces = " ".join(f'xmlns:{name}="{url}"' for name, url in NAMESPACES.items())
        title = quoteattr(f"{self.app}: {self.entity.title}")
        shapes = "".join(
            f'<bpmndi:BPMNShape id="v_{name}" bpmnElement="{name}">'
            f'<dc:Bounds x="{box.x}" y="{box.y}" width="{box.width}" height="{box.height}" />'
            "</bpmndi:BPMNShape>\n"
            for name, box in self.boxes.items()
        )
        lines = "".join(
            f'<bpmndi:BPMNEdge id="v_{name}" bpmnElement="{name}">'
            + "".join(f'<di:waypoint x="{x}" y="{y}" />' for x, y in points)
            + "</bpmndi:BPMNEdge>\n"
            for name, points in self.edges.items()
        )
        body = "\n".join(self.elements)
        return (
            f'<?xml version="1.0" encoding="UTF-8"?>\n<bpmn:definitions {spaces} '
            f'id="d_{self.entity.name}" targetNamespace="urn:saigonos:{self.schema}">\n'
            f'<bpmn:process id="{key}" name={title} isExecutable="true" '
            f'operaton:historyTimeToLive="{HISTORY}">\n{body}\n</bpmn:process>\n'
            f'<bpmndi:BPMNDiagram id="v"><bpmndi:BPMNPlane id="v_plane" bpmnElement="{key}">\n'
            f"{shapes}{lines}</bpmndi:BPMNPlane></bpmndi:BPMNDiagram>\n</bpmn:definitions>\n"
        )


def bpmn_of(schema: str, app: str, entity: Entity) -> str:
    if entity.workflow is None:
        raise ValueError(entity.name)
    return Drawing(schema, app, entity, entity.workflow).draw()
