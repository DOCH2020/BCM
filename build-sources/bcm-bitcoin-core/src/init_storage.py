"""Prepare the app mounts for the unprivileged Bitcoin services."""

import os
import stat


if __name__ == "__main__":
    for path in ("/node", "/settings", "/pool", "/telemetry"):
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if (info.st_uid, info.st_gid) != (1000, 1000):
                os.fchown(fd, 1000, 1000)
            if stat.S_IMODE(info.st_mode) != 0o700:
                os.fchmod(fd, 0o700)
        finally:
            os.close(fd)
