# SPDX-License-Identifier: Apache-2.0
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "saigonos" / "stack" / "core"))

from saigonos_core.expressions import Operand, read_formula  # noqa: E402
from saigonos_core.manifest import Manifest  # noqa: E402
from saigonos_core.modeling import described  # noqa: E402

CASES = json.loads((ROOT / "tests" / "formulas.json").read_text(encoding="utf-8"))
APPS = {
    "devices": ROOT / "examples" / "thiet-bi",
    "shop": ROOT / "tests" / "integration" / "apps" / "mua-sam",
    "leave": ROOT / "tests" / "integration" / "apps" / "don-nghi",
}
OPERANDS = {
    name: Operand(field["kind"], tuple(field.get("titles", {}).items()))
    for name, field in CASES["fields"].items()
}


def formula_of(case):
    formula = read_formula(case["formula"], OPERANDS)
    return {"result": formula.kind, "tree": formula.tree, "given": formula.given}


def app_of(folder):
    text = (folder / "saigonos-app.json").read_text(encoding="utf-8")
    manifest = Manifest.model_validate_json(text)
    return {"title": manifest.title, "entities": described(manifest.entities)}


def flow_app():
    flows = json.loads((ROOT / "tests" / "flows.json").read_text(encoding="utf-8"))
    roles = [{"name": name, "description": text} for name, text in flows["roles"].items()]
    named = {"name": flows["app"], "title": flows["title"], "version": "1.0.0", "roles": roles}
    manifest = Manifest.model_validate(named | {"entities": flows["entities"]})
    return {"title": manifest.title, "entities": described(manifest.entities)}


apps = {name: app_of(folder) for name, folder in APPS.items()} | {"flow": flow_app()}
print(json.dumps({"formulas": [formula_of(case) for case in CASES["formulas"]], **apps}))
