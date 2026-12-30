#!/bin/python
"""Local signed PyPkg repository. Only explicitly named /opt/bin entries."""
import os, json, sys, hashlib, base64, time

ROOT = "/usr/share/pypkg/"
DB = "/var/lib/pypkg/"
CACHE = "/var/cache/pypkg/"
BIN = "/opt/bin/"


def read(path):
    with open(path, "rb") as f:
        blob = f.read(1048577)
        if len(blob) > 1048576:
            raise ValueError("size limit")
        return blob


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify(data, sig, key):
    # OpenSSL 3 EVP, with the image-provisioned DER public key.
    import ctypes as c

    lib = c.CDLL("libcrypto.so.3")
    ptr = c.c_void_p

    def call(name, restype, types, *args):
        fn = getattr(lib, name)
        fn.argtypes = types
        fn.restype = restype
        return fn(*args)

    if len(key) != 44 or key[:12] != bytes.fromhex("302a300506032b6570032100") or len(sig) != 64:
        raise ValueError("invalid key or signature")
    pub = call(
        "EVP_PKEY_new_raw_public_key_ex",
        ptr,
        [ptr, c.c_char_p, ptr, ptr, c.c_size_t],
        None,
        b"ED25519",
        None,
        key[12:],
        32,
    )
    ctx = call("EVP_MD_CTX_new", ptr, [])
    try:
        if (
            not ctx
            or not pub
            or call("EVP_DigestVerifyInit", c.c_int, [ptr] * 5, ctx, None, None, None, pub) != 1
            or call(
                "EVP_DigestVerify",
                c.c_int,
                [ptr, ptr, c.c_size_t, ptr, c.c_size_t],
                ctx,
                sig,
                len(sig),
                data,
                len(data),
            )
            != 1
        ):
            raise ValueError("untrusted index")
    finally:
        call("EVP_MD_CTX_free", None, [ptr], ctx)
        call("EVP_PKEY_free", None, [ptr], pub)


def index():
    raw = read(ROOT + "index.json")
    verify(raw, read(ROOT + "index.sig"), read(ROOT + "key.der"))
    return json.loads(raw)


def simple(name):
    if not name or not name.isascii() or not name.isalnum() or len(name) > 48:
        raise ValueError("invalid package path")
    return name


def plan(repo, db, name, selected=None, stack=()):
    simple(name)
    if selected is None:
        selected = []
    if name in stack:
        raise ValueError("dependency cycle")
    if name in selected:
        return selected
    if name not in repo:
        raise ValueError("unknown package " + name)
    item = repo[name]
    if item["abi"] != "26.0" or item["architecture"] != "x86_64" or item["format"] != 1:
        raise ValueError("wrong ABI")
    if any(k in db or k in selected for k in item.get("conflicts", [])):
        raise ValueError("conflict")
    for dep in item["depends"]:
        if dep not in db:
            plan(repo, db, dep, selected, stack + (name,))
    selected.append(name)
    return selected


def atomic(path, data, mode=0o644):
    tmp = path + ".stage"
    with open(tmp, "xb") as f:
        f.write(data)
        f.flush()
        os.chmod(tmp, mode)
        os.fsync(f.fileno())
    os.replace(tmp, path)


def database():
    if not os.path.exists(DB + "db.json"):
        return dict(packages={}, history=[])
    return json.loads(read(DB + "db.json"))


def recover():
    path = DB + "pending"
    if not os.path.exists(path):
        return
    tx = json.loads(read(path))
    if database().get("id") != tx["id"]:
        for name, old in tx["before"].items():
            dest = BIN + simple(name)
            if os.path.exists(dest + ".stage"):
                os.unlink(dest + ".stage")
            if old is None:
                if os.path.exists(dest):
                    os.unlink(dest)
            else:
                atomic(dest, base64.b64decode(old), 0o755)
    os.unlink(path)


def perform(args):
    import fcntl

    dry = "--dry-run" in args
    args = [k for k in args if k != "--dry-run"]
    cmd = args.pop(0) if args else "list"
    name = args[0] if args else ""
    if len(args) > 1:
        raise ValueError("expected one package")
    repo = index()
    state = database()
    db = state["packages"]
    if cmd == "search":
        return "\n".join(
            k + " " + v["description"]
            for k, v in repo.items()
            if name.lower() in (k + " " + v["description"]).lower()
        )
    if cmd == "list":
        if name not in ("", "--installed", "--upgradable"):
            raise ValueError("list option")
        return "\n".join(
            k + " " + v["version"] + (" installed" if k in db else "")
            for k, v in repo.items()
            if not name or k in db and (name == "--installed" or db[k]["version"] != v["version"])
        )
    if cmd == "history":
        return json.dumps(state["history"])
    if cmd == "show":
        return json.dumps(repo[name], indent=2)
    if cmd == "depends":
        return " ".join(repo[name]["depends"])
    if cmd == "files":
        return "\n".join(db[name]["files"])
    if cmd in ("verify", "check"):
        for k in [name] if name else db:
            for path, h in db[k]["files"].items():
                if digest(read(path)) != h:
                    raise ValueError("modified " + path)
        return "Integrity OK"
    if cmd not in ("install", "remove", "purge", "update"):
        raise ValueError("unsupported operation")
    if os.getuid() and not dry:
        raise PermissionError("administrator required")
    if not dry:
        for folder in (DB, CACHE, BIN):
            os.makedirs(folder.rstrip("/"), exist_ok=True)
        lock = open("/run/pyinit/packages.lock", "a")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        recover()
        state = database()
        db = state["packages"]
    if cmd == "update":
        if not dry:
            atomic(CACHE + "index.json", read(ROOT + "index.json"))
        return f"Verified signed local index ({len(repo)} packages)"
    files = {}
    before = {}
    if cmd == "install":
        todo = plan(repo, db, name)
        for key in todo:
            entry = repo[key]
            raw = read(ROOT + key + ".pypkg")
            if digest(raw) != entry["sha256"]:
                raise ValueError("package checksum")
            payload = json.loads(raw)
            if payload["meta"] != {k: v for k, v in entry.items() if k != "sha256"}:
                raise ValueError("metadata mismatch")
            data = base64.b64decode(payload["script"], validate=True)
            if not data.startswith(b"#!/bin/python\n") or len(data) != entry["size"]:
                raise ValueError("payload")
            owned = {}
            for leaf in entry["commands"]:
                path = BIN + simple(leaf)
                if leaf in files:
                    raise ValueError("duplicate file")
                old = read(path) if os.path.exists(path) else None
                if old is not None and db.get(key, {}).get("files", {}).get(path) != digest(old):
                    raise ValueError("file conflict " + path)
                files[leaf] = data
                owned[path] = digest(data)
            db[key] = dict(
                files=owned,
                version=entry["version"],
                depends=entry["depends"],
                installed=time.time(),
            )
    else:
        todo = [name]
        if any(name in p["depends"] for p in db.values()):
            raise ValueError("package still required")
        for path, h in db.pop(name)["files"].items():
            if digest(read(path)) != h:
                raise ValueError("modified file " + path)
            files[simple(path.split("/")[-1])] = None
    message = cmd + " " + " ".join(todo)
    if dry:
        return "Plan " + message
    for leaf in files:
        path = BIN + leaf
        before[leaf] = base64.b64encode(read(path)).decode() if os.path.exists(path) else None
    state["id"] = os.urandom(12).hex()
    state["history"] = (state["history"] + [dict(time=time.time(), action=message)])[-100:]
    atomic(DB + "pending", json.dumps(dict(before=before, id=state["id"])).encode())
    try:
        for leaf, data in files.items():
            if data is None:
                os.unlink(BIN + leaf)
            else:
                atomic(BIN + leaf, data, 0o755)
        atomic(DB + "db.json", json.dumps(state).encode())
    finally:
        recover()
    return message + " OK"


if __name__ == "__main__":
    try:
        print(perform(sys.argv[1:]))
    except Exception as e:
        print("PyPkg:", e, file=sys.stderr)
        sys.exit(1)
