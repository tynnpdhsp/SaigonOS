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
    return {"title": manifest.title, "entities": described(manifest.entities, preview=True)}


def told_app(name):
    told = json.loads((ROOT / "tests" / f"{name}.json").read_text(encoding="utf-8"))
    roles = [{"name": role, "description": text} for role, text in told["roles"].items()]
    named = {"name": told["app"], "title": told["title"], "version": "1.0.0", "roles": roles}
    manifest = Manifest.model_validate(named | {"entities": told["entities"]})
    return {"title": manifest.title, "entities": described(manifest.entities, preview=True)}


apps = {name: app_of(folder) for name, folder in APPS.items()}
apps |= {"flow": told_app("flows"), "loans": told_app("automations")}
print(json.dumps({"formulas": [formula_of(case) for case in CASES["formulas"]], **apps}))
