"""Session accounts and Unix discretionary access checks for guest processes."""

import struct
from kernel.vfs import under

users = {"root": (0, 0, "/users/root"), "user": (1000, 1000, "/home/user")}
groups = {"root": 0, "user": 1000}
members = {}


def deny(code=13):
    raise OSError(code, "permission check")


def install(c):
    f = c.fs
    if not f.exists("/users"):
        f.mkdir("/users")
    if not f.exists("/users/root"):
        f.mkdir("/users/root")
    f.node("/users/root").mode = 0o700
    if f.exists("/root"):
        f.node("/root").mode = 0o700
    f.node("/tmp").mode = 0o1777
    f.virtual("/etc/passwd", lambda: database("/etc/passwd").decode())
    f.virtual("/etc/group", lambda: database("/etc/group").decode())
    if f.exists("/home/user/hello.py"):
        hello = f.node("/home/user/hello.py")
        if hasattr(hello, "uid"):
            hello.uid = hello.gid = 1000
    home = f.node("/home/user")
    if hasattr(home, "uid"):
        home.uid = home.gid = 1000
        home.mode = 0o700

    def add(argv, ctx):
        if not argv or len(argv) > 17:
            raise ValueError("useradd NAME [GROUP ...]")
        name = argv[0]
        if (
            not (
                name.isascii()
                and name[0:1].isalpha()
                and name.replace("_", "").isalnum()
                and len(name) <= 31
            )
            or name in groups
        ):
            raise ValueError("invalid or duplicate account")
        if any(g not in groups or g == "root" for g in argv[1:]):
            raise ValueError("unknown or reserved group")
        uid = max(groups.values()) + 1
        path = "/users/" + name
        f.mkdir(path)
        node = f.node(path)
        node.uid = node.gid = uid
        node.mode = 0o700
        users[name] = (uid, uid, path)
        groups[name] = uid
        members[name] = tuple(groups[g] for g in dict.fromkeys(argv[1:]))
        persist(f)
        ctx.stdout.write("Created %s uid=%d home=%s\n" % (name, uid, path))

    def run(argv, ctx):
        from kernel import elf, processes

        if len(argv) < 2 or argv[0] not in users:
            raise ValueError("runas USER COMMAND [ARGS ...]")
        exe = argv[1] if argv[1].startswith("/") else "/bin/" + argv[1]
        elf.archive()
        if exe not in elf.files or not exe.startswith("/bin/"):
            raise ValueError("unknown executable")
        p = elf.create(argv[2:], ctx, argv[1].split("/")[-1], exe, argv[0])
        return processes.foreground(p.pid, ctx, p.interactive)

    def groupadd(argv, ctx):
        if (
            len(argv) != 1
            or not argv[0][:1].isalpha()
            or not argv[0].isascii()
            or not argv[0].replace("_", "").isalnum()
            or len(argv[0]) > 31
            or argv[0] in groups
        ):
            raise ValueError("groupadd NEW_GROUP")
        gid = max(groups.values()) + 1
        groups[argv[0]] = gid
        persist(f)
        ctx.stdout.write("Created group %s gid=%d\n" % (argv[0], gid))

    c.commands.update(useradd=add, groupadd=groupadd, runas=run)


def database(path):
    if path == "/etc/passwd":
        return "".join(
            "%s:x:%d:%d:%s:%s:/bin/sh\n" % (k, u, g, k, h) for k, (u, g, h) in users.items()
        ).encode()
    return "".join(
        "%s:x:%d:%s\n" % (k, g, ",".join(n for n, v in members.items() if g in v))
        for k, g in groups.items()
    ).encode()


def init(p, name):
    p.user = name
    p.umask = 0o022
    p.uid, p.gid, p.home = users[name]
    p.ruid = p.suid = p.uid
    p.rgid = p.sgid = p.gid
    p.groups = (p.gid,) + members.get(name, ())
    p.tty = None
    if name != "user" or under(p.cwd, "/users"):
        p.cwd = p.home


def bits(p, uid, gid, mode, real=False):
    u, g = (p.ruid, p.rgid) if real else (p.uid, p.gid)
    if not u:
        return 7 if mode & 0o111 or mode & 0o40000 else 6
    return mode >> (6 if u == uid else 3 if g == gid or gid in p.groups else 0) & 7


def owner(p, path, node=None):
    if node is None:
        if p.fs.resolve(path)[0].kind == "ext2" and p.fs.exists(path):
            n = p.fs.node(path)
            return n.uid, n.gid
        if under(path, "/home") and path != "/home" and p.fs.resolve(path)[0].kind != "ramfs":
            return 1000, 1000
        if not under(path, "/users") and not under(path, "/tmp") and not under(path, "/home/user"):
            return 0, 0
        node = p.fs.node(path)
    return getattr(node, "uid", 0), getattr(node, "gid", 0)


def check(p, path, need, real=False):
    mode = p.meta(path)[0]
    if need & ~7:
        deny(22)
    if need & 2 and mode >> 12 != 2:
        p.writable(path)
    if need & ~bits(p, *owner(p, path), mode, real):
        deny()


def parent(p, path, remove=False):
    p.writable(path)
    folder = path.rsplit("/", 1)[0] or "/"
    check(p, folder, 3)
    if (
        remove
        and p.uid
        and p.meta(folder)[0] & 0o1000
        and p.uid != owner(p, folder)[0]
        and p.uid != owner(p, path)[0]
    ):
        deny(1)


def remember(p, path, node):
    if hasattr(node, "fat_slot"):
        vol, _ = p.fs.resolve(path)
        vol.attributes[node.fat_slot] = node


def created(p, path, mode):
    node = p.fs.node(path)
    if hasattr(node, "uid"):
        folder = p.fs.node(path.rsplit("/", 1)[0])
        inherit = folder.mode & 0o2000
        from kernel.fileops import touch

        touch(node)
        node.uid, node.gid = p.uid, folder.gid if inherit else p.gid
        node.mode = (mode & 0o1777 & ~p.umask) | (inherit if node.directory else 0)
        if hasattr(node, "fat_slot"):
            node.uid = node.gid = 1000
            remember(p, path, node)


def change(p, path, mode=None, uid=-1, gid=-1, node=None):
    p.writable(path)
    if node is None:
        p.meta(path)
        node = p.fs.node(path)
    if not hasattr(node, "uid"):
        deny(95)
    if p.uid and node.uid != p.uid:
        deny(1)
    if mode is not None:
        node.mode = mode & (
            0o3777 if not p.uid or node.gid == p.gid or node.gid in p.groups else 0o1777
        )
    else:
        u, g = uid & 0xFFFFFFFF, gid & 0xFFFFFFFF
        if hasattr(node, "fat_slot") and (
            u not in (1000, 0xFFFFFFFF) or g not in (1000, 0xFFFFFFFF)
        ):
            deny(95)
        if p.uid and (u not in (0xFFFFFFFF, p.uid) or g not in (0xFFFFFFFF, p.gid, *p.groups)):
            deny(1)
        if u != 0xFFFFFFFF:
            node.uid = u
        if g != 0xFFFFFFFF:
            node.gid = g
        if not node.directory:
            node.mode &= 0o1777
    from kernel.fileops import touch

    touch(node, False)
    remember(p, path, node)
    return 0


def identity(p, n, a, b, c):
    if n in (102, 104, 107, 108):
        return {102: p.ruid, 104: p.rgid, 107: p.uid, 108: p.gid}[n]
    if n == 115:
        if a and a < len(p.groups):
            return -22
        if a:
            p.put(b, struct.pack("<%dI" % len(p.groups), *p.groups))
        return len(p.groups)
    if n == 116:
        if p.uid:
            return -1
        if a > 64:
            return -22
        p.groups = struct.unpack("<%dI" % a, p.get(b, a * 4))
        return 0
    key = "uid" if n in (105, 113, 117, 118) else "gid"
    keys = ("r" + key, key, "s" + key)
    old = [getattr(p, k) for k in keys]
    if n in (118, 120):
        for ptr, value in zip((a, b, c), old):
            p.put(ptr, struct.pack("<I", value))
        return 0
    vals = [v & 0xFFFFFFFF for v in (a, b, c)]
    skip = 0xFFFFFFFF
    if n in (105, 106):
        if vals[0] == skip:
            return -22
        vals = [vals[0]] * 3 if not p.uid else [skip, vals[0], skip]
    elif n in (113, 114):
        if p.uid and vals[0] not in (skip, *old[:2]):
            return -1
        vals[2] = skip
        if vals[0] != skip or vals[1] not in (skip, old[0]):
            vals[2] = old[1] if vals[1] == skip else vals[1]
    if p.uid and any(v != skip and v not in old for v in vals):
        return -1
    for k, v in zip(keys, vals):
        if v != skip:
            setattr(p, k, v)
    return 0


def resolve(p, path, folder, follow):
    # Walk components in order. A '..' still requires search on the directory left.
    parts = [] if path.startswith("/") else folder.strip("/").split("/") if folder != "/" else []
    todo = path.split("/")[::-1]
    hops = 0
    while todo:
        parent = "/" + "/".join(parts)
        # The archive index has no symlinks and all its directories are
        # searchable. Still reject missing parents and file/.. traversals.
        if parts and p.fs.system and parent in p.fs.system.dirs:
            pass
        elif parts:
            if p.meta(parent)[0] >> 12 != 4:
                deny(20)
            check(p, parent, 1)
        part = todo.pop()
        if part == "..":
            if parts:
                parts.pop()
        elif part and part != ".":
            parts.append(part)
            name = "/" + "/".join(parts)
            if len(name) > 256:
                deny(36)
            if (
                p.uid not in (0, 1000)
                and parts[0] == "home"
                and len(parts) > 1
                and p.fs.resolve(name)[0].kind != "ramfs"
            ):
                deny()
            target = None
            if todo or follow:
                if parts[0] in ("tmp", "users", "home") and p.fs.exists(name):
                    target = getattr(p.fs.node(name), "target", None)
                elif name.startswith("/proc/self/"):
                    target = p.proc_link(name)
                    if target is not None and not target.startswith("/"):
                        deny(6)
            if target:
                hops += 1
                if hops > 40:
                    deny(40)
                parts.pop()
                if target.startswith("/"):
                    parts.clear()
                todo.extend(target.split("/")[::-1])
    result = "/" + "/".join(parts)
    if p.uid not in (0, 1000) and (
        under(result, "/mnt")
        or under(result, "/home")
        and result != "/home"
        and p.fs.resolve(result)[0].kind != "ramfs"
    ):
        deny()
    return result


def persist(f):
    if not getattr(f, "installed", False):
        return
    for path in ("/etc/group", "/etc/passwd"):
        f.writebytes(path + ".new", database(path))
        f.move(path + ".new", path)
    f.mounts["/"].sync()


def restore(root):
    restored = {}
    memberships = {}
    for line in root.read("/etc/group").splitlines():
        name, _, gid, names = line.split(":")
        restored[name] = int(gid)
        for member in names.split(","):
            if member:
                memberships.setdefault(member, []).append(int(gid))
    people = {}
    for line in root.read("/etc/passwd").splitlines():
        name, _, uid, gid, _, home, shell = line.split(":")
        if name in people or name not in restored or int(gid) != restored[name]:
            raise ValueError("account database")
        if name not in users and (
            int(uid) <= 1000 or home != "/users/" + name or not name.replace("_", "").isalnum()
        ):
            raise ValueError("account fields")
        people[name] = (int(uid), int(gid), home)
    if any(people.get(k) != v for k, v in users.items()):
        raise ValueError("system accounts")
    users.update(people)
    groups.update(restored)
    members.update(memberships)
