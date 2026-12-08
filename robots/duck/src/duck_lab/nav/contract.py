"""Moved to navcore.contract (RFC-0038 step 3); this name stays until step 8 removes the shims. The module itself is aliased, not
re-exported, so underscore names and a test's monkeypatch reach the one module object."""
import sys

import navcore.contract

sys.modules[__name__] = navcore.contract
