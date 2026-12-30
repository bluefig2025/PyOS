"""Password operations for the local desktop user, called by PID 1."""

import os, hashlib, hmac

SHADOW = "/etc/shadow"


def derive(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600000)


def enroll(password):
    if not 8 <= len(password) <= 128:
        raise ValueError("Use 8 to 128 characters")
    salt = os.urandom(16)
    record = "user:pbkdf2-sha256$600000$" + salt.hex() + "$" + derive(password, salt).hex() + "\n"
    name = SHADOW + ".new"
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(record)
        f.flush()
        os.fsync(f.fileno())
    os.replace(name, SHADOW)
    with open(SHADOW) as f:
        os.fsync(f.fileno())


def authenticate(password):
    with open(SHADOW) as f:
        record = f.read(512).strip()
    scheme, rounds, salt, digest = record.split("$")
    if scheme != "user:pbkdf2-sha256" or rounds != "600000":
        return False
    return hmac.compare_digest(derive(password, bytes.fromhex(salt)), bytes.fromhex(digest))
