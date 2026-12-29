"""Skip tests that need the application dependencies when they are absent.

The core suite stays runnable with the standard library alone.  The CI job
that installs requirements.txt sets REQUIRE_APP_DEPENDENCIES=1 so a missing
package fails loudly instead of silently skipping.
"""

import os
import unittest
from importlib.util import find_spec


def missing(*modules: str) -> list[str]:
    absent = [name for name in modules if find_spec(name) is None]
    if absent and os.environ.get("REQUIRE_APP_DEPENDENCIES") == "1":
        raise RuntimeError(f"Required application dependencies are missing: {absent}")
    return absent


def requires(*modules: str):
    absent = missing(*modules)
    return unittest.skipIf(bool(absent), f"optional dependencies not installed: {absent}")
