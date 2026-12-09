"""The navigator API's JSON Schema, one document (RFC-0033 §3.5): for each method of libs/runner/CONTRACT.md, the schema of its
params and of its result, JSON Schema 2020-12. Every list of names is `runfile.navcontract`'s; nothing here repeats one.

Where CONTRACT.md is exact the schema is: a field is required when the contract lists it without `?`, typed as the contract says, an
enum is the contract's tuple. Where it is silent (a field the duck's navigators send that the contract does not name) the field is
typed only if both navigators agree, and never required. Results are open: a minor version adds fields, so no result closes its
object. The checked-in file is `schemas/navigator-api-<CONTRACT>.json`, written by `python -m runfile.navschema --write` (`make
navigator-schema`); a test holds it equal to what this module builds now. Standard library only: a validator is the caller's."""

import json
import sys
from pathlib import Path

from runfile.navcontract import (API_METHODS, CALIBRATION_STATES, CONTRACT, GOAL_KINDS, GUARDRAILS, HARNESS_ANOMALIES, PAYLOAD_METHODS,
                                 STATES)
from runfile.schemas import _INT, _NUM, _STR, _obj

DRAFT = "https://json-schema.org/draft/2020-12/schema"
HERE = Path(__file__).resolve().parent / "schemas"
METHODS = API_METHODS + tuple(m for m in PAYLOAD_METHODS if m not in API_METHODS)


def path() -> Path:
    return HERE / f"navigator-api-{CONTRACT}.json"


def _ref(name: str) -> dict:
    return {"$ref": f"#/$defs/{name}"}


def _enum(values) -> dict:
    return {"type": "string", "enum": list(values)}


def _null(schema: dict) -> dict:
    return {"anyOf": [schema, {"type": "null"}]}


def _list(items: dict) -> dict:
    return {"type": "array", "items": items}


def _note(schema: dict, text: str) -> dict:
    return {**schema, "description": text}


_BOOL, _ANY_OBJECT = {"type": "boolean"}, {"type": "object"}
_NONE = _obj([])
_OK = _obj(["ok"], ok=_BOOL)
_XYYAW = _obj(["x", "y", "yaw"], x=_NUM, y=_NUM, yaw=_NUM)
_POSE_LIST = {"type": "array", "items": _NUM, "minItems": 3, "maxItems": 3}

_ERROR_BODY = _obj(["code", "message"], code=_STR, message=_STR, holder=_null(_STR))
_ERROR_RESULT = _note(_obj(["error"], error=_ERROR_BODY),
                      "A refusal the method means, as a result and not a JSON-RPC error. `code` is an open set: the contract names "
                      "busy, held, unknown_kind, no_camera, bad_start_pose, bad_pose, bad_anomaly and calibration.start's own, and a lease "
                      "that ended brings the gate's code.")
# `state` and `inventory` answer a bare string when no goal is running (the duck's navigator API), where every other method answers
# {code, message}: CONTRACT.md names neither, so both are taken.
_ERROR_ANY = {"anyOf": [_STR, _ERROR_BODY]}

_ANOMALY = _note(_obj(["anomaly", "source", "severity", "summary", "t", "n"], anomaly=_STR, source=_enum(("robot", "analysis", "harness")),
                      severity=_enum(("info", "minor", "major", "critical")), summary=_STR, values=_ANY_OBJECT, t=_NUM, n=_INT),
                 "RFC-0019 section 2.1's record with its time `t` and its number `n` in the run (contract 1.1); its other fields are open.")
_DECISION = _obj(["n", "text"], n=_INT, t=_null(_NUM), text=_STR, rule=_null(_STR), values=_ANY_OBJECT)
_OBJECT = _obj(["id", "kind", "x", "y", "n", "confirmed"], id=_STR, kind=_STR, x=_NUM, y=_NUM, n=_INT, confirmed=_BOOL, label=_null(_STR),
               seed=_null(_STR), unique=_BOOL, parts=_list({"type": "array", "items": _NUM}))
_BROKEN = _obj(["name", "detail"], name=_STR, detail=_STR)
_PROGRESS = _note(_obj([], elapsed_s=_NUM, guardrails_ok=_list(_STR), guardrails_robot_side=_list(_enum(GUARDRAILS)),
                       pose=_obj(["x", "y", "yaw", "frame"], x=_NUM, y=_NUM, yaw=_NUM, frame=_STR), distance_left_m=_NUM, legs=_INT,
                       plan={**_list(_list(_NUM)), "maxItems": 200}),
                  "The navigator's own account of the goal so far; the contract names `pose`, `guardrails_robot_side` and (1.12) `plan`: "
                  "the path still ahead, [x, y] points in the pose's frame, at most 200.")
_GRID = _note(_obj(["res_m", "origin", "width", "height", "cells"], res_m=_NUM, origin={"type": "array", "items": _NUM, "minItems": 2,
                                                                                         "maxItems": 2},
                   width=_INT, height=_INT, cells=_STR, units={"const": "site"}),
              "mapd's map.grid: `cells` has one character per cell, row-major from the lowest y, `?` unknown, `.` free, `#` occupied. "
              "`units` is there when the request asked for it (1.8).")
_PROCEDURE_PARAMS = _obj([], speed_mps=_NUM, seconds=_NUM, max_speed_mps=_NUM)
_MARK = _obj(["name", "wall_ns", "odom"], name=_enum(("start", "end")), wall_ns=_INT, odom={"type": "array", "items": _NUM})
_REFERENCE = _obj(["by"], by={"const": "truth"}, distance_m=_NUM)
_PROFILE = _obj(["checksum", "version", "source"], checksum=_null(_STR), version=_null(_INT), source=_null(_STR))
_PLACED = _obj(["pose", "frame"], pose=_obj(["x", "y", "yaw", "frame"], x=_NUM, y=_NUM, yaw=_NUM, frame=_STR), frame=_XYYAW)

SHARED = {
    "error_result": _ERROR_RESULT,
    "ok_result": _OK,
    "anomaly": _ANOMALY,
    "decision": _DECISION,
    "object": _OBJECT,
    "grid": _GRID,
}


def _answer_or_error(success: dict) -> dict:
    return {"oneOf": [success, _ref("error_result")]}


def _goal_start_params() -> dict:
    guardrail = _obj(["name"], name=_enum(GUARDRAILS), m=_NUM)
    conditions = _obj([], done_when=_obj([], within_s=_NUM), guardrails=_list(guardrail), clearance_m=_NUM)
    spec = _obj(["kind"], kind=_enum(GOAL_KINDS), params=_ANY_OBJECT, budget=_obj([], minutes=_NUM), conditions=conditions,
                start_pose=_XYYAW, not_enforced=_list(_enum(GUARDRAILS)), seed=_ANY_OBJECT, goal_run=_ANY_OBJECT, scene=_STR)
    # budget, params and conditions are listed without `?` in CONTRACT.md, but both navigators default each and the contract test
    # starts goals without a budget: only `kind` is required, and the point kind's own `params {x, y}`.
    spec["allOf"] = [{"if": {"properties": {"kind": {"const": "point"}}, "required": ["kind"]},
                      "then": {"required": ["params"], "properties": {"params": _obj(["x", "y"], x=_NUM, y=_NUM)}}}]
    return spec


def _goal_status_result() -> dict:
    return _note(_obj(
        ["state", "reason", "result", "broken"], state=_enum(STATES), reason=_null(_STR),
        result=_note({}, "Open: the goal kind's own answer (CONTRACT.md does not name its fields), null before a goal ends."),
        broken=_null(_BROKEN),
        pose=_note(_null(_POSE_LIST), "The payload's: its pose in its own map (x, y, yaw)."),
        run_key=_STR, progress=_PROGRESS, decisions=_list(_ref("decision")), decisions_n=_INT, anomalies=_list(_ref("anomaly")),
        anomalies_n=_INT, objects=_null(_list(_ref("object"))), objects_v=_INT),
        "The navigator API's additions (`progress` onward) are absent from its `idle` answer, which has the four required fields only.")


def _calibration_status_result() -> dict:
    status = _obj(["state", "procedure", "step", "reason", "params", "measured", "marks"], state=_enum(CALIBRATION_STATES),
                  procedure=_null(_STR), step=_null(_STR), reason=_null(_STR), params=_null(_ANY_OBJECT),
                  measured=_null(_obj([], odom_m=_NUM, speed_mps=_NUM, seconds=_NUM)), marks=_list(_MARK),
                  reference=_note(_null(_REFERENCE), "Added by a runner when the procedure is done; a navigator reached without one "
                                  "sends none, which is read as null."))
    status["allOf"] = [{"if": {"properties": {"procedure": {"const": "odometry_scale"}, "state": {"const": "done"}},
                               "required": ["procedure", "state"]},
                        "then": {"properties": {"measured": _obj(["odom_m", "speed_mps", "seconds"], odom_m=_NUM, speed_mps=_NUM,
                                                                  seconds=_NUM)}}}]
    return status


def _methods() -> dict:
    """{method: (params schema, result schema)} for every method of the contract."""
    no_params = _note(_NONE, "No params.")
    return {
        "hello": (_obj([], client=_STR), _note(_obj(
            ["name", "version", "contract", "kinds", "camera"], name=_STR, version=_STR,
            contract={"type": "string", "pattern": r"^\d+\.\d+$"}, kinds=_list(_enum(GOAL_KINDS)), camera=_BOOL,
            senses=_note(_obj(["drops"], drops=_BOOL), "Since 1.11: what the robot's plugin set senses; absent from an older navigator's answer.")),
            "`contract` is the contract's version the navigator speaks; a reader refuses another major (navcontract.check_hello).")),
        "goal.start": (_goal_start_params(), _answer_or_error(_obj(["run_key"], run_key=_STR, profile=_PROFILE, placed=_PLACED))),
        "goal.status": (_obj([], decisions_since=_INT, objects_since=_INT, anomalies_since=_INT), _goal_status_result()),
        "goal.cancel": (_obj([], reason=_STR), _ref("ok_result")),
        "goal.break": (_obj(["name", "detail"], name=_STR, detail=_STR), _ref("ok_result")),
        "goal.anomaly": (_obj(["kind", "summary"], kind=_enum(HARNESS_ANOMALIES), summary=_STR, values=_ANY_OBJECT),
                         _answer_or_error(_OK)),
        "map": (_obj([], units=_enum(("site",))), _ref("grid")),
        "state": (no_params, _note({"type": "object", "properties": {"error": _ERROR_ANY}},
                                   "robotd's latest robot.state while a goal runs, which the contract does not describe; {} before it "
                                   "has one.")),
        "objects": (no_params, _obj(["objects"], objects=_list(_ref("object")))),
        "inventory": (no_params, {"oneOf": [_obj(["objects", "rooms"], objects=_INT, rooms={"type": "object", "additionalProperties":
                                                                                              _list(_ANY_OBJECT)}),
                                            _obj(["error"], error=_ERROR_ANY)]}),
        "site_pose": (_obj(["odom"], odom=_XYYAW),
                      _answer_or_error(_obj(["x", "y", "yaw", "frame", "placed"], x=_NUM, y=_NUM, yaw=_NUM, frame={"const": "site"},
                                            placed=_BOOL))),
        "calibration.list": (no_params, _obj(["procedures"], procedures=_list(_obj(["id", "params"], id=_STR, params=_PROCEDURE_PARAMS)))),
        "calibration.start": (_obj(["procedure"], procedure=_STR, params=_obj([], speed_mps=_NUM, seconds=_NUM)),
                              _answer_or_error(_obj(["ok", "procedure", "params"], ok=_BOOL, procedure=_STR, params=_ANY_OBJECT))),
        "calibration.status": (no_params, _calibration_status_result()),
        "calibration.cancel": (no_params, _ref("ok_result")),
        "localise": (no_params, _obj(["pose"], pose=_POSE_LIST)),
        "stop": (no_params, _ref("ok_result")),
    }


def document() -> dict:
    """The whole schema: `$defs` holds `<method>.params` and `<method>.result` for each method, and the defs they share."""
    methods = _methods()
    if set(methods) != set(METHODS):
        raise ValueError(f"navcontract's methods and this schema's differ: {sorted(set(methods) ^ set(METHODS))}")
    defs = dict(SHARED)
    for method in METHODS:
        defs[f"{method}.params"], defs[f"{method}.result"] = methods[method]
    return {"$schema": DRAFT, "title": f"The navigator API, contract {CONTRACT}",
            "description": "Params and result of each method of libs/runner/CONTRACT.md; a method's schema is `#/$defs/<method>.params` "
                           "or `.result`. Generated by runfile.navschema: do not edit.",
            "$defs": defs}


def method_schema(method: str, part: str) -> dict:
    """A schema a validator takes as it is: `part` is "params" or "result"; the document's `$defs` come with it for the references."""
    return {"$schema": DRAFT, "$ref": f"#/$defs/{method}.{part}", "$defs": document()["$defs"]}


def text() -> str:
    return json.dumps(document(), indent=2, ensure_ascii=False) + "\n"


def main(argv: list) -> int:
    if argv == ["--write"]:
        for old in HERE.glob("navigator-api-*.json"):
            old.unlink()
        path().write_text(text())
        print(f"wrote {path()}")
        return 0
    if argv == ["--check"]:
        same = path().is_file() and path().read_text() == text()
        files = sorted(p.name for p in HERE.glob("navigator-api-*.json"))
        if same and files == [path().name]:
            print(f"{path().name} is what navschema builds")
            return 0
        print(f"{path().name} differs from what navschema builds (or another version's file is left): python -m runfile.navschema --write")
        return 1
    print("usage: python -m runfile.navschema --write | --check")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
