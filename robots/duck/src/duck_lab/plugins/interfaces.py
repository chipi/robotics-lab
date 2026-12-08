"""Moved to navcore.interfaces (RFC-0038 step 9); this name stays until step 8 removes the shims. The module itself is aliased, not
re-exported, so the Protocols are the one set of objects and an isinstance check against either path is the same check."""
import sys

import navcore.interfaces

sys.modules[__name__] = navcore.interfaces
