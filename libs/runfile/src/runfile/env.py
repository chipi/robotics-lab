"""The Observatory's environment variables, OBSERVATORY_<NAME>. The MINIVIEW_<NAME> names of before the rename are no
longer read (ADR-0041 decision 12)."""

import os

PREFIXES = ("OBSERVATORY_",)


def get(name: str, default=None):
    for prefix in PREFIXES:
        v = os.environ.get(prefix + name)
        if v:
            return v
    return default
