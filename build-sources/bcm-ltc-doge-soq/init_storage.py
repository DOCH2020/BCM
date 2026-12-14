"""Prepare only the six mounted directories for UID/GID 1000."""

import os
import stat


paths = ("/nodes/ltc", "/nodes/doge", "/nodes/soq", "/settings", "/pool", "/telemetry")
flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
for path in paths:
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if (info.st_uid, info.st_gid) != (1000, 1000):
            os.fchown(fd, 1000, 1000)
        if stat.S_IMODE(info.st_mode) != 0o700:
            os.fchmod(fd, 0o700)
    finally:
        os.close(fd)
