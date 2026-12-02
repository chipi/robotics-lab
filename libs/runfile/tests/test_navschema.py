"""The navigator API's JSON Schema (runfile/navschema.py, RFC-0033 section 3.5): the checked-in file is what the module builds now, it
has a params and a result for every method of the contract and no other, its enums are the contract's tuples, and every reference in
it resolves. A validator is not used here (the library is standard library only); the duck's contract test validates both navigators'
replies against it. Run: cd libs/runfile && uv run python tests/test_navschema.py"""

import json
from pathlib import Path

from helpers import Checks
from runfile import navcontract, navschema

check = Checks("navigator schema")

on_disk = json.loads(navschema.path().read_text())
check("the checked-in schema is what navschema builds now (regenerate: make navigator-schema)", navschema.path().read_text() == navschema.text())
check("it is the only navigator-api file: a new contract version renames it, it does not add a second",
      [p.name for p in navschema.HERE.glob("navigator-api-*.json")] == [f"navigator-api-{navcontract.CONTRACT}.json"])
check("libs/runner/CONTRACT.md names the file, so its text does not go stale when a version renames it",
      f"schemas/{navschema.path().name}" in (Path(__file__).resolve().parents[2] / "runner" / "CONTRACT.md").read_text())
check("its title names the contract's version", navcontract.CONTRACT in on_disk["title"], on_disk["title"])

defs = on_disk["$defs"]
methods = set(navcontract.API_METHODS) | set(navcontract.PAYLOAD_METHODS)
check("every method of the contract has a params and a result schema",
      all(f"{m}.params" in defs and f"{m}.result" in defs for m in methods), sorted(m for m in methods if f"{m}.result" not in defs))
named = {k.rsplit(".", 1)[0] for k in defs if k.endswith((".params", ".result"))}
check("and no method the contract does not have", named == methods, sorted(named ^ methods))


def walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk(v)


refs = [n["$ref"] for n in walk(on_disk) if "$ref" in n]
check("every $ref names a def of the document", all(r.startswith("#/$defs/") and r[len("#/$defs/"):] in defs for r in refs), refs)
check("and every def that is not a method's is used", {k for k in defs if k not in {f"{m}.{p}" for m in methods for p in ("params", "result")}}
      <= {r[len("#/$defs/"):] for r in refs})


def enum_of(schema_path: str, *keys):
    node = defs[schema_path]
    for k in keys:
        node = node["properties"][k]
    return node["enum"]


check("a goal status' state is the contract's STATES", enum_of("goal.status.result", "state") == list(navcontract.STATES))
check("a calibration status' state is the contract's CALIBRATION_STATES",
      enum_of("calibration.status.result", "state") == list(navcontract.CALIBRATION_STATES))
check("a goal's kind is the contract's GOAL_KINDS", enum_of("goal.start.params", "kind") == list(navcontract.GOAL_KINDS))
check("hello's kinds are the contract's GOAL_KINDS", defs["hello.result"]["properties"]["kinds"]["items"]["enum"] == list(navcontract.GOAL_KINDS))
check("a goal.start's not_enforced names are the contract's GUARDRAILS",
      defs["goal.start.params"]["properties"]["not_enforced"]["items"]["enum"] == list(navcontract.GUARDRAILS))
check("a goal.anomaly's kind is the contract's HARNESS_ANOMALIES", enum_of("goal.anomaly.params", "kind") == list(navcontract.HARNESS_ANOMALIES))

check.done()
