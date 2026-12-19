"""Run a trusted script with project imports only after macOS restrictions take effect."""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

PROFILE = """
(version 1)
(deny default)

(allow sysctl-read)
(allow file-read-metadata)
(allow file-read* (subpath "/System") (subpath "/usr") (subpath "/Library/Apple")
                  (subpath "/private/var/db/timezone") (literal "/private/etc/localtime")
                  (literal "/dev/null") (literal "/dev/urandom") (literal "/dev/random")
                  (subpath (param "BASE")) (subpath (param "ENV")) (subpath (param "SRC")))
(allow file-read* file-write* (subpath (param "TEMP")))
"""


def sandbox(src, arguments, python=sys.executable):
    with TemporaryDirectory() as name:
        temp = str(Path(name).resolve())
        cmd = [python, "-I", "-B", str(Path(__file__).resolve()), str(src), temp, *arguments]
        return subprocess.run(
            cmd,
            cwd=src,
            env=dict(HOME=temp, TMPDIR=temp, LANG="en_US.UTF-8", PATH="/usr/bin:/bin"),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=30,
            text=True,
        )


if __name__ == "__main__":
    # Enter the policy before making project code importable.
    import ctypes
    import runpy
    from ctypes import c_char_p

    _, src, temp, *args = sys.argv
    params = [
        b"SRC",
        os.fsencode(src),
        b"TEMP",
        os.fsencode(temp),
        b"BASE",
        os.fsencode(Path(sys.base_prefix).resolve()),
        b"ENV",
        os.fsencode(Path(sys.prefix).resolve()),
        None,
    ]
    init = ctypes.CDLL("/usr/lib/libsandbox.dylib").sandbox_init_with_parameters
    init.argtypes = [c_char_p, ctypes.c_uint64, ctypes.POINTER(c_char_p), ctypes.POINTER(c_char_p)]
    error = c_char_p()
    if init(PROFILE.encode(), 0, (c_char_p * len(params))(*params), ctypes.byref(error)):
        raise SystemExit("Required OS sandbox unavailable")
    sys.path[:0] = [src, str(Path(src) / "tests")]
    sys.argv = args
    runpy.run_path(args[0], run_name="__main__")
