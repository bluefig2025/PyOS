"""PyInit system unit loader and activation graph."""

import os, configparser, shlex

ROOTS = ("/usr/lib/pyinit/system", "/etc/pyinit/system", "/run/pyinit/system")
KEYS = {
    "Unit": "Description Documentation Requires Wants After Before Conflicts ConditionPathExists",
    "Service": "ExecStart Type Restart RestartSec TimeoutStartSec TimeoutStopSec Environment EnvironmentFile WorkingDirectory StandardOutput StandardError User Group",
    "Install": "WantedBy RequiredBy",
    "Mount": "What Where Type Options",
    "Socket": "ListenStream Unit",
    "Device": "SysPath",
    "Timer": "OnBootSec OnUnitActiveSec Unit",
    "Path": "PathExists Unit",
}


def valid(name):
    return (
        isinstance(name, str)
        and 1 < len(name) <= 90
        and name[:1].isalnum()
        and all(k.isascii() and (k.isalnum() or k in "._-@") for k in name)
        and name.endswith(
            (".target", ".service", ".timer", ".path", ".mount", ".socket", ".device")
        )
    )


def read(path, default=None):
    try:
        with open(path) as f:
            return f.read(65536).strip()
    except FileNotFoundError:
        if default is None:
            raise
        return default


def parse(name, source, overrides=()):
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.optionxform = str
    for data in (source, *overrides):
        cfg.read_string(data)
    if cfg.defaults():
        raise ValueError("unsupported DEFAULT")
    unit = {"source": source}
    for section in cfg.sections():
        if section not in KEYS:
            raise ValueError("unsupported " + section)
        if section not in ("Unit", "Install") and not name.endswith("." + section.lower()):
            raise ValueError("wrong unit type")
        for key, value in cfg[section].items():
            if key not in KEYS[section].split():
                raise ValueError("unsupported directive " + key)
            unit[key] = value
    for k in ("After", "Before", "Requires", "Wants", "Conflicts", "WantedBy", "RequiredBy"):
        unit[k] = unit.get(k, "").split()
        if not all(map(valid, unit[k])):
            raise ValueError("invalid dependency")
    if name.endswith(".service"):
        cmd = shlex.split(unit["ExecStart"])
        if not cmd[0].startswith("/"):
            raise ValueError("absolute executable required")
        unit["args"] = cmd
        if unit.get("Type", "simple") not in ("oneshot", "simple", "exec"):
            raise ValueError("unsupported Type")
        if unit.get("Restart", "no") not in ("no", "on-failure", "always"):
            raise ValueError("unsupported Restart")
        for k in ("StandardOutput", "StandardError"):
            if unit.get(k, "journal") != "journal":
                raise ValueError("journal required")
        if unit.get("User", "root") not in ("root", "user") or unit.get(
            "Group", unit.get("User", "root")
        ) != unit.get("User", "root"):
            raise ValueError("unsupported service credentials")
    if name.endswith(".device") and not unit["SysPath"].startswith("/sys/"):
        raise ValueError("expected sysfs path")
    if name.endswith(".mount"):
        if (
            unit.get("Type") != "ext2"
            or not unit["Where"].startswith("/mnt/")
            or not unit["What"].startswith("/dev/")
        ):
            raise ValueError("unsupported mount")
        if unit.get("Options", "ro") not in ("rw", "ro", "rw,sync"):
            raise ValueError("mount options")
    if name.endswith(".socket") and not unit["ListenStream"].startswith("/run/pyinit/services/"):
        raise ValueError("unsupported socket address")
    if name.endswith((".timer", ".path", ".socket")):
        if not valid(unit.get("Unit")) or not unit["Unit"].endswith(".service"):
            raise ValueError("invalid trigger unit")
        if name.endswith(".path") and not unit["PathExists"].startswith("/"):
            raise ValueError("absolute path required")
        if name.endswith(".timer") and not any(k in unit for k in ("OnBootSec", "OnUnitActiveSec")):
            raise ValueError("missing timer period")
    for k in ("RestartSec", "TimeoutStartSec", "TimeoutStopSec", "OnBootSec", "OnUnitActiveSec"):
        if k in unit:
            unit[k] = (
                next(
                    (
                        float(unit[k][: -len(s)]) * seconds
                        for s, seconds in (("min", 60), ("h", 3600), ("s", 1))
                        if unit[k].endswith(s)
                    ),
                    None,
                )
                if unit[k].endswith(("min", "s", "h"))
                else float(unit[k])
            )
            if not 0.05 <= unit[k] <= 86400:
                raise ValueError(k)
    return unit


def load():
    files = {}
    for root in ROOTS:
        for name in os.listdir(root):
            if valid(name):
                files[name] = root + "/" + name
    result = {}
    for name, path in files.items():
        drops = []
        for root in ROOTS:
            folder = root + "/" + name + ".d"
            if os.path.isdir(folder):
                drops.extend(
                    read(folder + "/" + key)
                    for key in sorted(os.listdir(folder))
                    if key.endswith(".conf")
                )
        result[name] = parse(name, read(path), drops)
    return result


def plan(units, name, enabled=()):
    requested = set()

    def add(n, required=True):
        if n in requested:
            return
        if n not in units:
            if required:
                raise ValueError("missing " + n)
            return
        requested.add(n)
        for k in units[n]["Requires"]:
            add(k)
        for k in units[n]["Wants"]:
            add(k, False)
        for k in enabled:
            if k in units and n in units[k]["WantedBy"] + units[k]["RequiredBy"]:
                add(k)

    add(name)
    prior = {}
    for n in requested:
        u = units[n]
        prior[n] = set(u["After"] + u["Requires"]) & requested
        prior[n].update(
            k
            for k in requested
            if n in units[k]["Before"] or k in enabled and n in units[k]["RequiredBy"]
        )
        if requested.intersection(u["Conflicts"]):
            raise ValueError("conflict " + n)
    order = []
    while prior:
        ready = sorted(n for n in prior if not prior[n])
        if not ready:
            raise ValueError("dependency cycle: " + " ".join(sorted(prior)))
        order.extend(ready)
        for n in ready:
            del prior[n]
        for x in prior.values():
            x.difference_update(ready)
    return order
