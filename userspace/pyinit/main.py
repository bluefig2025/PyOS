#!/bin/python
"""PyInit runs in its own address space. No privileged interpreter imports."""
import os, sys, time, socket, select, struct, json, shlex
from unitfiles import load, plan, valid, read
from pyjournal import Journal

CONFIG = "/etc/pyinit/"
RUN = "/run/pyinit/"
clock = time.monotonic


def write(path, text):
    # The kernel polls these paths. Publish only a closed, complete record.
    staged = path + ".new"
    with open(staged, "w") as f:
        f.write(text)
        f.flush()
        if path.startswith(CONFIG):
            os.fsync(f.fileno())
    os.replace(staged, path)


class Manager:
    def __init__(self):
        self.log = Journal()
        self.enabled = set()
        self.masked = set()
        self.units = {}
        self.state = {}
        self.jobs = {}
        self.streams = {}
        self.order = []
        self.starts = {}
        self.pending = {}
        self.triggers = {}
        self.clients = {}
        self.listeners = {}
        self.activation = None
        self.next_check = 0
        self.exiting = False
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(RUN + "control")
        self.server.listen(12)
        self.default = read(CONFIG + "default.target", "graphical.target")
        self.log.log("pyinit", "PID 1 started", 1)
        try:
            self.reload()
            self.start(self.default)
        except Exception as e:
            self.log.log("pyinit", "Recovery console: " + str(e), 1, 3)
        write(
            RUN + "ready",
            (
                self.default
                if self.state.get(self.default, {}).get("state") == "active"
                else "rescue.target"
            ),
        )

    def reload(self):
        units = load()
        enabled = set(read(CONFIG + "enabled", "").split())
        masks = set(read(CONFIG + "masked", "").split())
        for name in units:
            plan(units, name, enabled)
        if any(
            n not in units or (n.endswith((".mount", ".socket")) and units[n] != self.units[n])
            for n in self.order
        ):
            raise ValueError("stop deleted units first")
        self.units, self.enabled, self.masked = units, enabled, masks
        for name in units:
            self.state.setdefault(name, dict(state="inactive", pid=None, restarts=0))

    def record(self, name, state, **kw):
        self.state[name].update(state=state, **kw)
        self.log.log(name, state + " " + str(kw), 1, 3 if state == "failed" else 6)

    def spawn(self, name, u):
        env = os.environ.copy()
        if "EnvironmentFile" in u:
            for line in read(u["EnvironmentFile"]).splitlines():
                if line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    env[k] = v
        for pair in shlex.split(u.get("Environment", "")):
            k, v = pair.split("=", 1)
            env[k] = v
        cmd = u["args"]
        out, w = os.pipe()
        er, ew = os.pipe()
        try:
            pid = os.fork()
        except OSError:
            for fd in (out, w, er, ew):
                os.close(fd)
            raise
        if not pid:
            try:
                os.close(out)
                os.close(er)
                if self.activation and self.activation[0] == name:
                    os.dup2(self.activation[1].fileno(), 3)
                    os.set_inheritable(3, True)
                    env.update(LISTEN_FDS="1", LISTEN_PID=str(os.getpid()))
                os.dup2(w, 1)
                os.dup2(w, 2)
                os.close(w)
                if u.get("User") == "user":
                    os.setgroups([])
                    os.setgid(1000)
                    os.setuid(1000)
                    env.update(HOME="/home/user", USER="user", LOGNAME="user")
                os.chdir(u.get("WorkingDirectory", "/"))
                os.execve(cmd[0], cmd, env)
            except BaseException as e:
                os.write(ew, str(e).encode()[:512])
            os._exit(126)
        os.close(w)
        os.close(ew)
        self.jobs[pid] = name
        self.streams[out] = (pid, name, 1000 if u.get("User") == "user" else 0)
        self.record(name, "activating", pid=pid, started=clock(), reason="")
        try:
            if not select.select([er], [], [], min(2, u.get("TimeoutStartSec", 2)))[0]:
                os.kill(pid, 9)
                raise ValueError("exec timeout")
            err = os.read(er, 512)
            if err:
                raise ValueError(err.decode(errors="replace"))
        finally:
            os.close(er)
        if u.get("Type") == "oneshot":
            deadline = clock() + u.get("TimeoutStartSec", 15)
            while pid in self.jobs:
                self.step(0.04, False)
                if clock() > deadline and pid in self.jobs:
                    os.kill(pid, 9)
                    raise ValueError("start timeout")
            if self.state[name]["state"] == "failed":
                raise ValueError("oneshot failed")
        else:
            self.record(name, "active", pid=pid)

    def start(self, name):
        if self.exiting:
            raise ValueError("shutting down")
        for n in plan(self.units, name, self.enabled):
            u = self.units[n]
            s = self.state[n]
            if s["state"] == "active":
                continue
            try:
                if n in self.masked:
                    raise ValueError("masked")
                if s["pid"]:
                    raise ValueError("still running")
                if not os.path.exists(u.get("ConditionPathExists", "/")):
                    raise ValueError("condition failed")
                for dep in u["Requires"] + [
                    k for k in self.enabled if k in self.units and n in self.units[k]["RequiredBy"]
                ]:
                    if self.state[dep]["state"] != "active":
                        raise ValueError("requires " + dep)
                for k in self.units:
                    if self.state[k]["state"] == "active" and (
                        k in u["Conflicts"] or n in self.units[k]["Conflicts"]
                    ):
                        self.stop(k)
                self.pending.pop(n, None)
                if n.endswith(".service"):
                    recent = self.starts[n] = [
                        t for t in self.starts.get(n, []) if t > clock() - 15
                    ]
                    if len(recent) >= 5:
                        raise ValueError("start limit")
                    recent.append(clock())
                    self.spawn(n, u)
                else:
                    if n.endswith(".mount"):
                        import ctypes

                        flags = {"ro": 1, "rw": 0, "rw,sync": 16}[u.get("Options", "ro")]
                        if ctypes.CDLL(None).mount(
                            u["What"].encode(), u["Where"].encode(), b"ext2", flags, None
                        ):
                            raise ValueError("mount failed")
                    if n.endswith(".device") and not os.path.exists(u["SysPath"]):
                        raise ValueError("device missing")
                    if n.endswith(".socket"):
                        sock = socket.socket(socket.AF_UNIX)
                        sock.bind(u["ListenStream"])
                        sock.listen(8)
                        self.listeners[n] = sock
                    if n.endswith(".timer"):
                        self.triggers[n] = clock() + u.get("OnBootSec", u.get("OnUnitActiveSec", 1))
                    if n.endswith(".path"):
                        self.triggers[n] = False
                    self.record(n, "active", started=clock())
                if n in self.order:
                    self.order.remove(n)
                self.order.append(n)
            except Exception as e:
                self.record(n, "failed", reason=str(e))
                if n == name:
                    raise

    def stop(self, n):
        self.pending.pop(n, None)
        self.triggers.pop(n, None)
        for k in reversed(self.order[:]):
            if (
                n in self.units.get(k, {}).get("Requires", [])
                and self.state[k]["state"] == "active"
            ):
                self.stop(k)
        s = self.state[n]
        pid = s["pid"]
        if pid:
            self.record(n, "deactivating")
            for sig, timeout in ((15, self.units[n].get("TimeoutStopSec", 1)), (9, 1)):
                if pid not in self.jobs:
                    break
                try:
                    os.kill(pid, sig)
                except ProcessLookupError:
                    pass
                end = clock() + timeout
                while pid in self.jobs and clock() < end:
                    self.step(0.03, False)
            if pid in self.jobs:
                raise ValueError("stop timeout")
        if n in self.listeners:
            self.listeners.pop(n).close()
        if n.endswith(".mount") and s["state"] == "active":
            import ctypes

            if ctypes.CDLL(None).umount(self.units[n]["Where"].encode()):
                raise ValueError("unmount failed")
        self.record(n, "inactive", pid=None)
        if n in self.order:
            self.order.remove(n)

    def reap(self):
        while True:
            try:
                pid, status = os.waitpid(-1, os.WNOHANG)
            except ChildProcessError:
                return
            if pid <= 0:
                return
            code = os.waitstatus_to_exitcode(status)
            name = self.jobs.pop(pid, None)
            if name is None:
                self.log.log("pyinit", f"collected orphan {pid} status {code}", 1)
                continue
            s = self.state[name]
            u = self.units[name]
            manual = s["state"] == "deactivating" or self.exiting
            result = "inactive" if manual or not code else "failed"
            if not manual and not code and u.get("Type") == "oneshot":
                result = "active"
            self.record(
                name, result, pid=None, exit=code, ended=clock(), signal=-code if code < 0 else 0
            )
            policy = u.get("Restart")
            if not manual and (policy == "always" or code and policy == "on-failure"):
                self.pending[name] = clock() + u.get("RestartSec", 1)

    def query(self, args, peer):
        pid, uid, gid = peer
        tool = args.pop(0)
        if tool in ("pyjournal", "journalctl"):
            return self.log.query(args)
        grants = read("/proc/pyadmin").splitlines()
        if tool in ("enroll", "login"):
            from authentication import authenticate, enroll

            if len(args) != 1:
                raise ValueError("credential required")
            if tool == "enroll" and str(pid) + " pyusers" in grants:
                enroll(args[0])
                self.log.log("logind.service", "Desktop password changed", pid, uid=uid, gid=gid)
                return "Password saved. Sign-in is required on the next X session."
            if tool == "login" and str(pid) + " pygreeter" in grants:
                if clock() < getattr(self, "retry_at", 0):
                    raise ValueError("Please wait before trying again")
                self.retry_at = clock() + 2
                if authenticate(args[0]):
                    write(RUN + "signed-in", str(pid))
                    self.log.log(
                        "logind.service", "Desktop user authenticated", pid, uid=uid, gid=gid
                    )
                    return "ok"
                self.log.log("logind.service", "Sign-in failed", pid, 4, uid, gid)
            raise PermissionError("Sign-in or authorization failed")
        if tool == "pypkg":
            if uid and str(pid) + " pypackages" not in grants:
                raise PermissionError("administrator required")
            if not args or args[0] not in ("install", "remove", "update"):
                raise ValueError("package action")
            from pypkg import perform

            result = perform(args)
            self.log.log("pypkg", result, pid, uid=uid, gid=gid)
            return result
        if tool not in ("pyctl", "systemctl"):
            raise ValueError("unknown tool")
        cmd = args.pop(0) if args else "status"
        if len(args) > 1:
            raise ValueError("expected one unit")
        n = args[0] if args else self.default
        if not valid(n):
            raise ValueError("bad name")
        if cmd in ("reboot", "poweroff", "halt"):
            if uid:
                raise PermissionError("administrator required")
            write(RUN + "power", "reboot" if cmd == "reboot" else "shutdown")
            return "Reboot requested" if cmd == "reboot" else "Shutdown requested"
        if cmd == "list-timers":
            return "\n".join(
                f"{k} {v:.2f} {self.units[k]['Unit']}"
                for k, v in self.triggers.items()
                if k.endswith(".timer")
            )
        if cmd == "get-default":
            return self.default
        if cmd == "list-unit-files":
            return "\n".join(
                k
                + " "
                + (
                    "masked"
                    if k in self.masked
                    else "enabled" if k in self.enabled else "static/disabled"
                )
                for k in sorted(self.units)
            )
        if cmd == "list-units" or cmd == "status" and not args:
            return "PyInit PID 1\n" + "\n".join(
                f"{k} {self.state[k]['state']} pid={self.state[k]['pid']}"
                for k in sorted(self.units)
            )
        if cmd == "list-dependencies":
            return "\n".join(plan(self.units, n, self.enabled))
        if cmd == "daemon-reload" and not uid:
            self.reload()
            return "reloaded"
        if n not in self.units:
            raise ValueError("unknown unit")
        s = self.state[n]
        if cmd == "cat":
            if uid:
                raise PermissionError("administrator required")
            return self.units[n]["source"]
        if cmd in ("show", "status"):
            return json.dumps(dict(unit=n, **s))
        if cmd in ("is-active", "is-failed", "is-enabled"):
            yes = n in self.enabled if cmd == "is-enabled" else s["state"] == cmd[3:]
            if not yes:
                raise ValueError("no")
            return "yes"
        if uid and str(pid) + " pyservices" not in grants:
            raise PermissionError("administrator required")
        if cmd == "isolate" and n.endswith(".target"):
            goal = plan(self.units, n, self.enabled)
            for k in reversed(self.order[:]):
                if k in self.order and k not in goal:
                    self.stop(k)
            self.start(n)
        elif cmd == "start":
            self.start(n)
        elif cmd == "stop":
            self.stop(n)
        elif cmd in ("restart", "try-restart"):
            if cmd == "restart" or s["state"] == "active":
                self.stop(n)
                self.start(n)
        elif cmd == "reset-failed":
            self.starts.pop(n, None)
            if s["state"] == "failed":
                self.record(n, "inactive")
        elif cmd in ("enable", "disable", "mask", "unmask"):
            key = "enabled" if cmd in ("enable", "disable") else "masked"
            group = getattr(self, key).copy()
            (group.add if cmd in ("enable", "mask") else group.discard)(n)
            if key == "enabled":
                for k in self.units:
                    plan(self.units, k, group)
            write(CONFIG + key, "\n".join(sorted(group)))
            setattr(self, key, group)
        elif cmd == "set-default" and n.endswith(".target"):
            write(CONFIG + "default.target", n + "\n")
            self.default = n
        else:
            raise ValueError("unsupported pyctl operation")
        self.log.log("pyctl", cmd + " " + n, pid, uid=uid, gid=gid)
        return cmd + " " + n + " OK"

    def handle(self, s):
        buf, expiry = self.clients[s]
        try:
            data = s.recv(4096)
            if not data or len(buf) + len(data) > 4096:
                raise ValueError("message length")
            buf += data
            if not buf.endswith(b"\n"):
                self.clients[s] = (buf, expiry)
                return
            version, args = json.loads(buf)
            if (
                version != 1
                or type(args) != list
                or not 1 <= len(args) <= 16
                or not all(type(a) == str and len(a) < 256 for a in args)
            ):
                raise ValueError("invalid message")
            peer = struct.unpack("3i", s.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            reply = [0, self.query(args, peer)]
        except Exception as e:
            reply = [1, str(e)]
        try:
            s.sendall(json.dumps(reply).encode() + b"\n")
        except OSError:
            pass
        self.clients.pop(s, None)
        s.close()

    def step(self, timeout=0.2, control=True):
        watch = list(self.streams)
        ready = {}
        if control:
            watch.extend([self.server, *self.clients])
            for name, sock in self.listeners.items():
                target = self.units[name]["Unit"]
                if target in self.state and not self.state[target]["pid"]:
                    ready[sock] = (name, target)
                    watch.append(sock)
        for fd in select.select(watch, [], [], timeout)[0]:
            if fd in ready:
                name, target = ready[fd]
                self.activation = (target, fd)
                try:
                    if self.state[target]["state"] == "active":
                        self.stop(target)
                    self.start(target)
                except Exception as e:
                    self.stop(name)
                    self.record(name, "failed", reason=str(e))
                finally:
                    self.activation = None
            elif fd is self.server:
                s, _ = fd.accept()
                if len(self.clients) >= 12:
                    s.close()
                else:
                    self.clients[s] = (b"", clock() + 3)
            elif fd in self.clients:
                self.handle(fd)
            elif fd in self.streams:
                pid, name, uid = self.streams[fd]
                data = os.read(fd, 4096)
                if data:
                    self.log.log(name, data.decode(errors="replace").rstrip(), pid, 6, uid, uid)
                else:
                    self.streams.pop(fd)
                    os.close(fd)
        self.reap()
        if not control:
            return
        for s, (buf, end) in list(self.clients.items()):
            if clock() > end:
                self.clients.pop(s)
                s.close()
        if clock() > self.next_check:
            self.next_check = clock() + 2
            self.log.kernel()
            for name in self.order[:]:
                if name.endswith(".device") and not os.path.exists(self.units[name]["SysPath"]):
                    self.stop(name)
        for name, t in list(self.pending.items()):
            if clock() >= t:
                self.pending.pop(name, None)
                self.state[name]["restarts"] += 1
                try:
                    self.start(name)
                except Exception:
                    pass
        for n, t in list(self.triggers.items()):
            u = self.units[n]
            if n.endswith(".path"):
                now = self.triggers[n] = os.path.exists(u["PathExists"])
                if t or not now:
                    continue
            elif clock() < t:
                continue
            elif "OnUnitActiveSec" in u:
                self.triggers[n] = clock() + u["OnUnitActiveSec"]
            else:
                self.stop(n)
            name = u["Unit"]
            try:
                if name in self.state and self.state[name]["state"] == "active":
                    self.stop(name)
                self.start(name)
            except Exception as e:
                self.log.log(n, str(e), 1, 3)

    def run(self):
        while not os.path.exists(RUN + "stopping"):
            try:
                self.step()
            except Exception as e:
                self.log.log("pyinit", str(e), 1, 3)
                time.sleep(0.5)
        self.exiting = True
        self.server.close()
        for n in reversed(self.order[:]):
            if n in self.order:
                self.stop(n)
        self.log.log("pyinit", "shutdown", 1)
        self.log.sync()


if __name__ == "__main__":
    assert os.getpid() == 1 and not os.getuid()
    Manager().run()
