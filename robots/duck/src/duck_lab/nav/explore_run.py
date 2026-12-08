"""Moved to navcore.explorer (RFC-0038 step 6c: the explorer is robot-neutral; the duck's recovery numbers reach it through the navigator's
kit, `nav.kit.recovery`); this name stays until step 8 removes the shims. The module itself is aliased, not re-exported, so a test's
monkeypatch reaches the one module object."""
import sys

import navcore.explorer

sys.modules[__name__] = navcore.explorer
