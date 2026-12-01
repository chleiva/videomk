"""Runs pytest with numpy, Pillow, resvg and imageio-ffmpeg UNAVAILABLE TO THE LAMBDA CODE (not to the test files): any `import` made by a module under backend/lambdas of one of them raises ModuleNotFoundError, exactly as on a layer that
does not ship them. Used by tests/test_split_import_closure_r337b.py in a subprocess."""
import builtins
import sys

BLOCK = ("numpy", "PIL", "resvg_py", "imageio_ffmpeg", "scipy")
_real = builtins.__import__


def _guard(name, globals=None, locals=None, fromlist=(), level=0):
    top = name.split(".")[0]
    if level == 0 and top in BLOCK and "/backend/lambdas/" in str((globals or {}).get("__file__", "")):
        raise ModuleNotFoundError(f"No module named '{top}' (blocked: this function's layer does not ship it)", name=top)
    return _real(name, globals, locals, fromlist, level)


builtins.__import__ = _guard
import pytest  # noqa: E402

sys.exit(pytest.main(sys.argv[1:]))
