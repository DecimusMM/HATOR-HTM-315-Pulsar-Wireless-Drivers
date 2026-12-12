#!/usr/bin/env python3
"""
macrod_client.py - everything the Pulsar GUI needs from the macrod macro daemon. Standard library only.

macrod itself (C, see macrod/macrod.c) plays the macros. This module only:
  * reads/writes its config  ~/.config/macrod/macros.conf   (load / save / save_checked)
  * talks to its API socket  $XDG_RUNTIME_DIR/macrod.sock   (request / daemon_running / ...)
  * starts the daemon if it is not running                  (start_daemon)
  * imports macros from the old pulsar-linux/macros.json    (migrate_old)

Macro dict shape (same as the old pulsar_macros.py):
    {"trigger": "f13" | "none", "script": "key ctrl+c\\nwait 100", "repeat": 1, "hold": False}
"""
import json, os, re, shutil, socket, subprocess, sys, tempfile

TRIGGERS = [f"f{n}" for n in range(13, 25)]
NAME_RE = re.compile(r"[A-Za-z0-9_-]{1,48}")
_HEADER = re.compile(r"^\[macro[ \t]+([^\]\s]+)[ \t]*\]$")
_OPTION = re.compile(r"^(trigger|repeat|hold)[ \t]*=[ \t]*(.*)$")


def _config_home():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")


CFG_DIR = os.path.join(_config_home(), "macrod")
CFG = os.path.join(CFG_DIR, "macros.conf")
LOG = os.path.join(CFG_DIR, "macrod.log")
OLD_JSON = os.path.join(_config_home(), "pulsar-linux", "macros.json")


# ---------------------------------------------------------------- config file
def load(path=None):
    """Read macros.conf. Unknown/blank lines outside a [macro] section are ignored."""
    try:
        with open(path or CFG, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return {}
    macros, cur = {}, None
    for raw in text.splitlines():
        s = raw.strip()
        h = _HEADER.match(s)
        if h:
            name = h.group(1)
            if name in macros:
                cur = None                      # duplicate name: the daemon skips it too
            else:
                cur = {"trigger": "none", "lines": [], "repeat": 1, "hold": False}
                macros[name] = cur
            continue
        if cur is None or not s:
            continue
        o = _OPTION.match(s)
        if o:
            key, val = o.group(1), o.group(2).strip()
            if key == "trigger":
                cur["trigger"] = val.lower() if val.lower() in TRIGGERS else "none"
            elif key == "repeat":
                try:
                    cur["repeat"] = max(1, min(int(val), 9999))
                except ValueError:
                    cur["repeat"] = 1
            else:
                cur["hold"] = val.lower() in ("yes", "true", "1", "on")
            continue
        cur["lines"].append(s)
    return {n: {"trigger": m["trigger"], "script": "\n".join(m["lines"]),
                "repeat": m["repeat"], "hold": m["hold"]} for n, m in macros.items()}


def render(macros):
    out = ["# macrod config. Pulsar Control rewrites this file when you save a macro",
           "# (comments outside macros are not kept). Syntax: see macrod/macros.conf", ""]
    for name in sorted(macros):
        m = macros[name]
        if not NAME_RE.fullmatch(name):
            raise ValueError(f"bad macro name {name!r}: use 1-48 letters, numbers, _ or -")
        trigger = m.get("trigger", "none")
        if trigger != "none" and trigger not in TRIGGERS:
            raise ValueError(f"bad trigger {trigger!r}")
        out += [f"[macro {name}]", f"trigger = {trigger}",
                f"repeat = {max(1, min(int(m.get('repeat', 1)), 9999))}",
                f"hold = {'yes' if m.get('hold') else 'no'}"]
        for line in str(m.get("script", "")).splitlines():
            line = line.strip()
            if not line:
                continue
            if _HEADER.match(line) or _OPTION.match(line):
                raise ValueError(f"script line {line!r} looks like a config option; steps only")
            out.append(line)
        out.append("")
    return "\n".join(out)


def _write_text(text):
    os.makedirs(CFG_DIR, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="macros-", suffix=".tmp", dir=CFG_DIR)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, CFG)                    # atomic: the daemon never sees a half-written file
    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass


def save(macros):
    if not isinstance(macros, dict):
        raise ValueError("macros must be a dictionary")
    _write_text(render(macros))


def free_trigger(macros):
    """First F13..F24 not used by any saved macro or (if macrod is running) by anything macrod knows about."""
    used = {m.get("trigger") for m in macros.values()}
    try:
        ok, lines = request("TRIGGERS")
        if ok:
            for line in lines:
                p = line.split()
                if len(p) >= 3 and p[0] == "TRIGGER" and p[2] != "free":
                    used.add(p[1])
    except OSError:
        pass
    for t in TRIGGERS:
        if t not in used:
            return t
    raise ValueError("no free trigger keys left (F13-F24 are all used)")


def save_checked(macros, name=None):
    """save() and, when macrod is running, make it reload and confirm it accepted macro `name`.
    If macrod rejects it, the previous file is restored and ValueError explains why."""
    try:
        with open(CFG, encoding="utf-8") as f:
            old = f.read()
    except OSError:
        old = None
    save(macros)
    if not daemon_running():
        return "saved; macrod is not running, so the macro has not been checked yet"
    try:
        ok, lines = request("RELOAD", timeout=3.0)
        warns = [l[5:] for l in lines if l.startswith("WARN ")]
        accepted = ok
        if ok and name is not None:
            ok2, listing = request("LIST")
            accepted = ok2 and any(l.split()[:2] == ["MACRO", name] for l in listing)
    except OSError as e:
        return f"saved; could not reach macrod to check it ({e})"
    if not accepted:
        if old is None:
            try:
                os.unlink(CFG)
            except OSError:
                pass
        else:
            _write_text(old)
        try:
            request("RELOAD", timeout=3.0)
        except OSError:
            pass
        mine = [w for w in warns if name and f"macro {name}" in w] or warns
        raise ValueError("macrod rejected the macro:\n" + ("\n".join(mine) or "unknown error (see macrod.log)"))
    return "saved"


# ---------------------------------------------------------------- daemon API
def sock_path():
    rt = os.environ.get("XDG_RUNTIME_DIR")
    return os.path.join(rt, "macrod.sock") if rt else f"/tmp/macrod-{os.getuid()}.sock"


def request(cmd, timeout=1.0):
    """Send one command. Returns (ok, lines). Raises OSError if macrod is not reachable."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    buf = b""
    try:
        s.connect(sock_path())
        s.sendall((cmd.strip() + "\n").encode())
        while True:
            chunk = s.recv(4096)
            if not chunk:
                break
            buf += chunk
            lines = buf.decode(errors="replace").splitlines()
            if buf.endswith(b"\n") and lines and lines[-1].startswith(("OK", "ERR")):
                break
    finally:
        s.close()
    lines = buf.decode(errors="replace").splitlines()
    return bool(lines) and lines[-1].startswith("OK"), lines


def daemon_running():
    try:
        return request("PING")[0]
    except OSError:
        return False


def daemon_macro_count():
    """Number of macros macrod has loaded, or None if it is not running."""
    try:
        ok, lines = request("LIST")
        return int(lines[-1].split()[1]) if ok else None
    except (OSError, ValueError, IndexError):
        return None


def daemon_quit():
    try:
        request("QUIT")
    except OSError:
        pass


def find_daemon():
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (shutil.which("macrod"), os.path.join(here, "macrod", "macrod"), os.path.join(here, "macrod"),
                 os.path.join(os.path.expanduser("~"), ".local", "bin", "macrod"),
                 "/usr/lib/hator-pulsar/macrod", "/usr/bin/macrod"):
        if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def start_daemon():
    """Launch macrod detached from this process (it keeps running after the GUI closes)."""
    exe = find_daemon()
    if not exe:
        raise FileNotFoundError("macrod binary not found - build it with: cc -O2 -o macrod macrod.c -lpthread "
                                "and put it in ~/.local/bin")
    os.makedirs(CFG_DIR, mode=0o700, exist_ok=True)
    log = open(LOG, "a", encoding="utf-8")
    try:
        subprocess.Popen([exe], stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                         start_new_session=True, close_fds=True)
    finally:
        log.close()


# ---------------------------------------------------------------- migration from the old Python engine
def migrate_old():
    """One-time import of ~/.config/pulsar-linux/macros.json (keeps each macro's trigger key, because the
    mouse's button map already points at it). Returns True if anything was imported."""
    if not os.path.exists(OLD_JSON) or load():
        return False
    try:
        with open(OLD_JSON, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict):
        return False
    macros, used = {}, set()
    for name, spec in data.items():
        if (not isinstance(name, str) or not NAME_RE.fullmatch(name) or not isinstance(spec, dict)
                or spec.get("trigger") not in TRIGGERS or spec["trigger"] in used
                or not isinstance(spec.get("script"), str)):
            continue
        try:
            repeat = int(spec.get("repeat", 1))
        except (TypeError, ValueError):
            repeat = 1
        macros[name] = {"trigger": spec["trigger"], "script": spec["script"],
                        "repeat": max(1, min(repeat, 9999)), "hold": bool(spec.get("hold", False))}
        used.add(spec["trigger"])
    if not macros:
        return False
    save(macros)
    try:
        os.replace(OLD_JSON, OLD_JSON + ".migrated")
    except OSError:
        pass
    try:
        request("RELOAD", timeout=3.0)
    except OSError:
        pass
    return True


if __name__ == "__main__":
    # tiny CLI for debugging:  python3 macrod_client.py PING | LIST | ...
    if len(sys.argv) < 2:
        sys.exit("usage: macrod_client.py COMMAND [ARGS]")
    try:
        ok, lines = request(" ".join(sys.argv[1:]))
    except OSError as e:
        sys.exit(f"cannot reach macrod: {e}")
    print("\n".join(lines))
    sys.exit(0 if ok else 1)
