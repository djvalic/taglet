# taglet: writing a file whole or not at all.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import os
import tempfile

FILE_MODE = 0o644
DIR_MODE = 0o755


def write_atomic(path, text):
    d = os.path.dirname(path)
    if not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
        os.chmod(d, DIR_MODE)
    try:
        mode = (os.stat(path).st_mode & 0o777) | FILE_MODE
    except FileNotFoundError:
        mode = FILE_MODE
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=d)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
