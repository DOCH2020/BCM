import os


for path in ("/node", "/settings", "/pool"):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if (os.fstat(fd).st_uid, os.fstat(fd).st_gid) != (1000, 1000):
            os.fchown(fd, 1000, 1000)
        os.fchmod(fd, 0o700)
    finally:
        os.close(fd)
