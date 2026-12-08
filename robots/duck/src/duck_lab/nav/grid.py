"""Moved to navcore.grid (RFC-0038 step 3); this name stays until step 8 removes the shims. The module itself is aliased, not
re-exported, so underscore names and a test's monkeypatch reach the one module object."""
import sys

import navcore.grid

sys.modules[__name__] = navcore.grid
