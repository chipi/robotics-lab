"""Moved to navcore.side_drops (RFC-0038 step 5b); this name stays until step 8 removes the shims. The module itself is aliased, not
re-exported, so a test's monkeypatch reaches the one module object."""
import sys

import navcore.side_drops

sys.modules[__name__] = navcore.side_drops
