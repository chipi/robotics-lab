"""Moved to navcore.client (RFC-0038 step 6b: the robot protocol's client is the core's, the LEGO connector speaks it too); this name stays
until step 8 removes the shims. The module itself is aliased, not re-exported, so a test's monkeypatch reaches the one module object."""
import sys

import navcore.client

sys.modules[__name__] = navcore.client
