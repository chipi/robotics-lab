"""Moved to navcore.camera (RFC-0038 step 6c: the navigator's camera client is the core's; any robot with a recogniser on a socket uses it);
this name stays until step 8 removes the shims. The module itself is aliased, not re-exported, so a test's monkeypatch reaches the one module object."""
import sys

import navcore.camera

sys.modules[__name__] = navcore.camera
