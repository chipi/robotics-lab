"""Validates a navigator's traffic against the navigator API's JSON Schema (runfile.navschema, RFC-0033 section 3.5). `Watch` wraps the
`call` of the navigator classes a test drives: each request is checked against its method's params schema and each reply, as the wire
would carry it (a JSON round trip: a tuple is a list, a value the wire cannot carry is an error), against its result schema. The
problems are collected, not raised, so a test says what it expects of them."""

import copy
import json
from collections import defaultdict

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match

from runfile import navschema

_VALIDATORS = {}


def _validator(method: str, part: str) -> Draft202012Validator:
    if (method, part) not in _VALIDATORS:
        schema = navschema.method_schema(method, part)
        Draft202012Validator.check_schema(schema)
        _VALIDATORS[(method, part)] = Draft202012Validator(schema)
    return _VALIDATORS[(method, part)]


def problem(method: str, part: str, instance) -> str | None:
    """Why `instance` is not a valid params ("params") or result ("result") of `method`, or None when it is."""
    err = best_match(_validator(method, part).iter_errors(json.loads(json.dumps(instance))))
    return None if err is None else f"{method} {part}: {err.message} at /{'/'.join(str(p) for p in err.absolute_path)}"


class Watch:
    def __init__(self, *classes):
        self.reached = defaultdict(set)         # class name -> the methods it answered
        self.last = {}                          # (class name, method) -> its latest reply, for a test to damage
        self.bad_requests, self.bad_replies, self.replies = [], [], 0      # (method, params, why, the reply or None when it raised)
        for cls in classes:
            self._wrap(cls)

    def _wrap(self, cls):
        original, name, watch = cls.call, cls.__name__, self

        def call(nav, method, p):
            known = method in navschema.METHODS
            why = problem(method, "params", p) if known else None
            try:
                reply = original(nav, method, p)
            except Exception:
                if why:
                    watch.bad_requests.append((method, p, why, None))
                raise
            if why:
                watch.bad_requests.append((method, p, why, reply))
            if known:
                watch.reached[name].add(method)
                watch.replies += 1
                watch.last[(name, method)] = copy.deepcopy(reply)
                if bad := problem(method, "result", reply):
                    watch.bad_replies.append((name, method, bad))
            return reply

        cls.call = call
