"""Moved to navcore.anomaly (RFC-0038 step 6a); this name stays until step 8 removes the shims. The module itself is aliased, not
re-exported, so underscore names and a test's monkeypatch reach the one module object."""
import sys

import navcore.anomaly

sys.modules[__name__] = navcore.anomaly
