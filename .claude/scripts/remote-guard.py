#!/usr/bin/env python3
"""remote-guard.py — PreToolUse (Bash) hook for commands that act on other machines.

Mike's rule (2026-11-13): Claude may run the project's scripts and any remote
command that cannot break anything; a potentially dangerous write or removal
needs his explicit permission, behind a clear warning. Bash(*) is allowed in
every project, so without this an `ssh host 'ufw enable'` or `doctl compute
droplet delete` ran unprompted.

Recognised: ssh, scp, rsync, sftp, doctl, tofu/terraform, ansible,
ansible-playbook, adb, cfgutil — also behind sudo/env/timeout/nohup and one
level of `bash -c`. Every other command is not this hook's business.

  read-only (status, logs, list, -t config tests, plan, --check, pull a
  copy)                                   -> silent allow
  anything else on a remote               -> ask: REMOTE CHANGE
  data loss (rm, dd, docker rm, destroy)  -> ask: ⚠ DESTRUCTIVE
  access loss (sshd, firewall, network,
  sudoers/PAM, reboot, router commit)     -> ask: ⚠ LOCKOUT RISK

Unknown means change: a remote command the read-only list does not name asks.
project.json `remote_guard.read_only` adds first words Mike has cleared;
`remote_guard.enabled: false` turns the hook off. Unparseable input, or the
hook's own failure: silent allow (a guard that errors would block every Bash
call). python3 standard library only. Always exits 0.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys

CHANGE, DESTRUCTIVE, LOCKOUT = 1, 2, 3
LABEL = {CHANGE: "REMOTE CHANGE", DESTRUCTIVE: "⚠ DESTRUCTIVE", LOCKOUT: "⚠ LOCKOUT RISK"}
ADVICE = {
    CHANGE: "It writes to a machine other than this one. Allow only if this is the change Mike asked for.",
    DESTRUCTIVE: "It can delete data or resources with no undo unless a backup exists. Confirm a "
                 "current backup or snapshot before allowing.",
    LOCKOUT: "It can cut off access to the machine (ssh, firewall, network, sudo, reboot). Keep a "
             "second session or console access open, and have a rollback ready, before allowing.",
}

# ---------------------------------------------------------------- remote shell
READ_ONLY = set("""
cat head tail less ls ll stat file find grep egrep fgrep rg wc du df free uptime w who whoami id
hostname uname date ps pgrep pstree top ss netstat lsof ping dig nslookup host traceroute mtr
journalctl env printenv echo printf true false test [ which type readlink realpath md5sum
sha1sum sha256sum cksum diff cmp sort uniq cut awk tr column jq yq sed tree lsblk blkid
findmnt mount lscpu lsusb lspci dmesg last lastlog getent locale timedatectl hostnamectl
nproc vmstat iostat sar sleep basename dirname pwd ifconfig
""".split())
SUBCMD_READ = {   # first word -> sub-commands that only read
    "systemctl": {"status", "is-active", "is-enabled", "is-failed", "list-units", "list-unit-files",
                  "list-timers", "list-sockets", "show", "cat", "--version"},
    "service": {"status", "--status-all"},
    "docker": {"ps", "logs", "inspect", "images", "image", "stats", "version", "info", "top", "port",
               "volume", "network", "compose"},  # volume/network/compose re-checked below
    "git": {"status", "log", "diff", "show", "branch", "remote", "rev-parse", "describe", "fetch",
            "ls-files", "ls-remote", "config", "tag", "blame"},
    "apt": {"list", "show", "policy", "search"}, "apt-cache": {"policy", "show", "search", "depends"},
    "dpkg": {"-l", "-L", "-s", "--list", "--status", "--listfiles"},
    "brew": {"list", "info", "outdated", "config", "doctor", "--version"},
    "restic": {"snapshots", "ls", "check", "stats", "cat", "find", "diff", "version"},
    "resticprofile": {"show", "snapshots", "status", "version", "profiles"},
    "uci": {"show", "get", "export", "changes"}, "opkg": {"list", "list-installed", "info", "status"},
    "ufw": {"status"}, "nft": {"list"}, "crontab": {"-l"},
    "ip": {"a", "addr", "address", "r", "route", "l", "link", "n", "neigh", "-br", "-4", "-6", "rule"},
    "getprop": set(), "dumpsys": set(), "pm": {"list", "path"}, "settings": {"get", "list"},
}
CONFIG_TESTS = {("nginx", "-t"), ("nginx", "-T"), ("sshd", "-t"), ("sshd", "-T"), ("apachectl", "-t"),
                ("apachectl", "configtest"), ("visudo", "-c"), ("named-checkconf", ""), ("haproxy", "-c")}
DESTRUCTIVE_CMDS = {"rm", "rmdir", "dd", "shred", "wipefs", "truncate", "fdisk", "parted", "sfdisk",
                    "mkswap", "userdel", "groupdel", "deluser", "firstboot", "mtd", "mv"}
LOCKOUT_CMDS = {"reboot", "shutdown", "poweroff", "halt", "ufw", "iptables", "ip6tables", "nft",
                "iptables-restore", "ifdown", "ifup", "netplan", "nmcli", "passwd", "usermod", "chage",
                "visudo", "sysupgrade", "wifi", "pfctl", "firewall-cmd"}
LOCKOUT_UNITS = re.compile(r"^(sshd?|ssh\.socket|networking|network|NetworkManager|systemd-networkd|"
                           r"firewall|ufw|nftables|iptables|wg-quick@.*|zerotier-one|tailscaled|dropbear)"
                           r"(\.service)?$")
LOCKOUT_PATHS = re.compile(r"(/etc/ssh/|/etc/sudoers|/etc/pam\.d/|/etc/network|/etc/netplan/|"
                           r"/etc/config/(network|firewall|dropbear)|/etc/fstab|/boot/|authorized_keys|"
                           r"/etc/hosts\.(allow|deny)|/etc/nftables|/etc/iptables|/etc/ufw/)")
WRAPPERS = {"sudo", "env", "nohup", "nice", "ionice", "time", "command", "exec", "stdbuf"}


def split_commands(cmd: str) -> list[list[str]]:
    """Simple commands of a shell line; a redirect stays in as '>' plus target."""
    lex = shlex.shlex(cmd, posix=True, punctuation_chars=";&|()<>")
    lex.whitespace_split = True
    out, cur = [], []
    for t in lex:
        if t and all(c in ";&|()" for c in t):
            out.append(cur); cur = []
        else:
            cur.append(t)
    out.append(cur)
    return [c for c in out if c]


def unwrap(c: list[str]) -> list[str]:
    """Strip sudo/env/timeout-style prefixes."""
    while c:
        w = os.path.basename(c[0])
        if w in WRAPPERS:
            c = c[1:]
            while c and (c[0].startswith("-") or ("=" in c[0] and w == "env")):
                c = c[2:] if (w == "sudo" and c[0] in ("-u", "-g", "-C")) else c[1:]
        elif w == "timeout":
            c = [x for x in c[1:] if not x.startswith("-")][1:]
        else:
            return c
    return c


def redirect_targets(c: list[str]) -> tuple[list[str], list[str]]:
    """(words without redirects, files written by > or >>)."""
    words, outs, i = [], [], 0
    while i < len(c):
        t = c[i]
        if t in (">", ">>", ">|") or (t == "&" and i + 1 < len(c) and c[i + 1] == ">"):
            j = i + 1
            while j < len(c) and c[j] in (">", "&"):
                j += 1
            if j < len(c):
                outs.append(c[j])
            if words and words[-1].isdigit():
                words.pop()
            i = j + 1
            continue
        if t == "<":
            i += 2
            continue
        words.append(t); i += 1
    return words, [o for o in outs if o not in ("/dev/null", "/dev/stderr", "/dev/stdout")]


def classify_shell(cmd: str, extra_ro: set[str]) -> tuple[int, str]:
    """Worst tier of a command line run on a remote shell, with the offending part."""
    try:
        cmds = split_commands(cmd)
    except ValueError:
        return CHANGE, cmd
    worst, why = 0, ""
    for c in cmds:
        tier, part = classify_simple(c, extra_ro)
        if tier > worst:
            worst, why = tier, part
    return worst, why


def classify_simple(c: list[str], extra_ro: set[str]) -> tuple[int, str]:
    raw = " ".join(c)
    words, outs = redirect_targets(unwrap(c))
    if outs:
        return (LOCKOUT if any(LOCKOUT_PATHS.search(o) for o in outs) else CHANGE), raw
    if not words:
        return 0, raw
    w0, rest = os.path.basename(words[0]), words[1:]
    sub = rest[0] if rest else ""
    if w0 in ("bash", "sh", "zsh", "dash", "ash") and "-c" in rest:
        i = rest.index("-c")
        return classify_shell(rest[i + 1], extra_ro) if i + 1 < len(rest) else (CHANGE, raw)
    in_place = w0 in ("sed", "perl") and any(a.startswith("-i") or a == "--in-place" for a in rest)
    if any(LOCKOUT_PATHS.search(a) for a in rest) and (in_place or w0 not in READ_ONLY | extra_ro):
        return LOCKOUT, raw                       # sed -i /etc/ssh/..., tee /etc/sudoers.d/x
    if w0 in LOCKOUT_CMDS:
        if (w0, sub) in {("ufw", "status"), ("nft", "list")} or (w0 in ("iptables", "ip6tables")
                                                                  and set(rest) & {"-L", "-S", "--list"}):
            return 0, raw
        return LOCKOUT, raw
    if w0 in ("systemctl", "service"):
        verb = sub if w0 == "systemctl" else (rest[1] if len(rest) > 1 else "")
        unit = rest[1] if (w0 == "systemctl" and len(rest) > 1) else sub
        if verb in SUBCMD_READ["systemctl"] | SUBCMD_READ["service"] or not verb:
            return 0, raw
        if verb in ("reboot", "poweroff", "halt", "kexec", "isolate", "rescue", "emergency"):
            return LOCKOUT, raw
        if verb in ("stop", "restart", "reload", "disable", "mask", "kill", "try-restart",
                    "reload-or-restart") and LOCKOUT_UNITS.match(unit or ""):
            return LOCKOUT, raw
        return (DESTRUCTIVE if verb in ("stop", "disable", "mask", "kill") else CHANGE), raw
    if w0 == "uci" and sub == "commit":
        return (LOCKOUT if (len(rest) < 2 or rest[1] in ("network", "firewall", "dropbear", "wireless"))
                else CHANGE), raw
    if w0 in ("/etc/init.d/network", "/etc/init.d/firewall", "/etc/init.d/dropbear"):
        return (0 if sub in ("status", "enabled") else LOCKOUT), raw
    if w0 in DESTRUCTIVE_CMDS:
        return DESTRUCTIVE, raw
    if w0 in ("chmod", "chown", "chgrp") and any(a in ("-R", "--recursive") for a in rest):
        return DESTRUCTIVE, raw
    if w0 == "docker":
        if sub in ("rm", "rmi", "kill", "stop", "prune") or (sub in ("system", "volume", "image",
                                                                      "network", "container")
                                                              and set(rest) & {"prune", "rm"}):
            return DESTRUCTIVE, raw
        if sub == "compose":
            verb, args = "", rest[1:]
            while args:                     # skip global options and their values
                a = args.pop(0)
                if a in ("-f", "--file", "-p", "--project-name", "--env-file", "--profile",
                         "--project-directory", "--ansi", "--parallel"):
                    args = args[1:]
                elif not a.startswith("-"):
                    verb = a; break
            if verb in ("down", "rm", "kill", "stop"):
                return DESTRUCTIVE, raw
            return (0 if verb in ("ps", "logs", "config", "ls", "images", "top", "version") else CHANGE), raw
        if sub in ("volume", "network", "image"):
            return (0 if len(rest) > 1 and rest[1] in ("ls", "inspect", "list") else CHANGE), raw
    if w0 in ("apt", "apt-get", "yum", "dnf", "opkg", "apk") and sub in ("remove", "purge", "autoremove",
                                                                        "erase", "del"):
        return DESTRUCTIVE, raw
    if w0 == "restic" and sub in ("forget", "prune", "unlock", "key"):
        return DESTRUCTIVE, raw
    if w0 == "git" and (set(rest) & {"--force", "-f", "--hard", "clean"} and sub in ("push", "reset", "clean")):
        return DESTRUCTIVE, raw
    if w0 in ("mysql", "mariadb", "psql", "sqlite3") and re.search(r"\b(DROP|DELETE|TRUNCATE)\b", raw, re.I):
        return DESTRUCTIVE, raw
    if w0 == "crontab" and "-r" in rest:
        return DESTRUCTIVE, raw
    if w0 in ("sed", "perl") and any(a.startswith("-i") or a == "--in-place" for a in rest):
        return (LOCKOUT if any(LOCKOUT_PATHS.search(a) for a in rest) else CHANGE), raw
    if w0 == "find" and set(rest) & {"-delete", "-exec", "-execdir", "-ok", "-fprint"}:
        return (DESTRUCTIVE if "-delete" in rest or "rm" in rest else CHANGE), raw
    if w0 == "sysctl":
        return (CHANGE if ("-w" in rest or any("=" in a for a in rest)) else 0), raw
    if w0 in ("curl", "wget"):
        writes = set(rest) & {"-d", "--data", "--data-raw", "--data-binary", "-F", "--form", "-T",
                              "--upload-file", "-o", "-O", "--output", "--post-data"}
        method = next((rest[i + 1] for i, a in enumerate(rest[:-1]) if a in ("-X", "--request")), "GET")
        return (CHANGE if writes or method.upper() not in ("GET", "HEAD") else 0), raw
    if (w0, sub) in CONFIG_TESTS or (w0, "") in CONFIG_TESTS:
        return 0, raw
    if w0 in SUBCMD_READ:
        ok = SUBCMD_READ[w0]
        if w0 in ("getprop", "dumpsys") or sub in ok or (w0 == "ip" and (not sub or sub in ok)):
            if w0 == "ip" and set(rest) & {"add", "del", "delete", "set", "flush", "change", "replace"}:
                return LOCKOUT, raw
            if w0 == "git" and sub in ("config", "tag", "branch", "remote") and len(rest) > 2 \
                    and not set(rest) & {"-l", "--list", "-v", "--get", "show"}:
                return CHANGE, raw
            return 0, raw
        return CHANGE, raw
    if w0 in READ_ONLY or w0 in extra_ro:
        return 0, raw
    return CHANGE, raw


# ------------------------------------------------------------- local commands
SSH_OPTS_WITH_ARG = set("bcDEeFIiJLlmOopQRSWwB")


def ssh_parts(args: list[str]) -> tuple[str, str]:
    """(host, remote command) of an ssh argument list."""
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            i += 1; break
        if a.startswith("-") and len(a) > 1:
            if a[-1] in SSH_OPTS_WITH_ARG and len(a) == 2:
                i += 2
            else:
                i += 1
            continue
        break
    if i >= len(args):
        return "", ""
    return args[i], " ".join(args[i + 1:])


def is_remote_path(a: str) -> bool:
    return bool(re.match(r"^([\w.@-]+):(?!//)", a)) and not a.startswith("-")


def first_verb(rest: list[str]) -> list[str]:
    return [a for a in rest if not a.startswith("-")]


def classify_local(c: list[str], extra_ro: set[str], tracked) -> tuple[int, str, str]:
    """(tier, host-or-tool, offending part) for one local simple command."""
    words, _ = redirect_targets(unwrap(c))
    if not words:
        return 0, "", ""
    w0, rest = os.path.basename(words[0]), words[1:]
    raw = " ".join(words)
    if w0 in ("bash", "sh", "zsh") and "-c" in rest:
        i = rest.index("-c")
        return classify_line(rest[i + 1], extra_ro, tracked) if i + 1 < len(rest) else (0, "", "")
    if w0 in ("ssh", "autossh", "mosh"):
        host, remote = ssh_parts(rest)
        if not host or not remote:
            return 0, host, raw                   # login / -N tunnel / control: nothing runs
        stripped = remote.strip()
        if re.fullmatch(r"(sudo\s+)?(bash|sh)(\s+-[sxe]+)*", stripped):
            src = c[c.index("<") + 1] if "<" in c and c.index("<") + 1 < len(c) else ""
            if src and tracked(src):
                return 0, host, raw               # the project's own (reviewed) script
            return CHANGE, host, f"{raw}  (script via stdin — contents not inspected)"
        tier, part = classify_shell(remote, extra_ro)
        return tier, host, part
    if w0 in ("scp", "rsync", "sftp"):
        if w0 == "sftp":
            return CHANGE, first_verb(rest)[0] if first_verb(rest) else "", raw
        paths = [a for a in rest if not a.startswith("-")]
        if w0 == "rsync" and ("--dry-run" in rest or any(re.fullmatch(r"-[A-Za-z]*n[A-Za-z]*", a) for a in rest)):
            return 0, "", raw
        if paths and is_remote_path(paths[-1]):
            host = paths[-1].split(":", 1)[0]
            dest = paths[-1].split(":", 1)[1]
            if w0 == "rsync" and any(a.startswith("--delete") or a == "--remove-source-files" for a in rest):
                return DESTRUCTIVE, host, raw
            return (LOCKOUT if LOCKOUT_PATHS.search(dest) else CHANGE), host, raw
        return 0, "", raw                         # pulling a copy from the remote
    if w0 == "doctl":
        v = set(first_verb(rest))
        if v & {"delete", "rm", "rebuild", "power-off", "shutdown", "destroy", "purge", "restore"}:
            return DESTRUCTIVE, "DigitalOcean", raw
        if v & {"reboot", "power-cycle", "disable"} or (v & {"firewall"} and v & {"update", "remove-rules",
                                                                                     "remove-droplets"}):
            return LOCKOUT, "DigitalOcean", raw
        if not v or v & {"list", "ls", "get", "account", "balance", "version", "completion", "help",
                         "invoice", "actions"} and not v & {"create", "update", "add", "assign", "tag"}:
            return 0, "", raw
        return CHANGE, "DigitalOcean", raw
    if w0 in ("tofu", "terraform", "terragrunt"):
        v = first_verb(rest)
        sub = v[0] if v else ""
        if sub == "destroy" or (sub == "apply" and "-destroy" in rest):
            return DESTRUCTIVE, w0, raw
        if sub in ("apply", "import", "taint", "untaint", "refresh", "force-unlock") or \
                (sub == "state" and len(v) > 1 and v[1] in ("rm", "mv", "push", "replace-provider")):
            return CHANGE, w0, raw
        return 0, "", raw
    if w0 == "ansible-playbook":
        if set(rest) & {"--check", "-C", "--syntax-check", "--list-hosts", "--list-tasks", "--list-tags"}:
            return 0, "", raw
        return CHANGE, "ansible", raw + "  (review the playbook; run with --check first)"
    if w0 == "ansible":
        mod = next((rest[i + 1] for i, a in enumerate(rest[:-1]) if a in ("-m", "--module-name")), "command")
        arg = next((rest[i + 1] for i, a in enumerate(rest[:-1]) if a in ("-a", "--args")), "")
        if "--check" in rest or "-C" in rest or mod in ("ping", "setup", "gather_facts", "debug"):
            return 0, "", raw
        if mod in ("command", "shell", "raw", "ansible.builtin.command", "ansible.builtin.shell"):
            tier, part = classify_shell(arg, extra_ro)
            return tier, "ansible", part or raw
        return CHANGE, "ansible", raw
    if w0 == "adb":
        v = first_verb(rest)
        sub = v[0] if v else ""
        if sub in ("devices", "version", "get-state", "get-serialno", "help", "logcat", "pull", "bugreport"):
            return 0, "", raw
        if sub == "shell":
            cmd = " ".join(v[1:])
            if not cmd:
                return CHANGE, "android device", raw + "  (interactive shell)"
            if re.search(r"\b(reboot|wipe|recovery)\b", cmd):
                return LOCKOUT, "android device", raw
            if re.search(r"\bpm\s+(uninstall|clear|disable)", cmd):
                return DESTRUCTIVE, "android device", raw
            tier, part = classify_shell(cmd, extra_ro)
            return tier, "android device", part
        if sub in ("uninstall", "reboot", "root", "unroot", "remount", "disable-verity", "sideload"):
            return (LOCKOUT if sub in ("reboot", "root", "unroot", "disable-verity") else DESTRUCTIVE), \
                "android device", raw
        return CHANGE, "android device", raw
    if w0 == "cfgutil":
        v = [a for a in first_verb(rest) if not a.startswith("ECID")]
        sub = v[0] if v else ""
        if sub in ("erase", "restore", "remove-profile", "remove-app", "revive"):
            return DESTRUCTIVE, "Apple device", raw
        if sub in ("list", "get", "help", "version", "list-backups", "syslog") or sub.startswith("get"):
            return 0, "", raw
        return CHANGE, "Apple device", raw
    return 0, "", ""


def classify_line(cmd: str, extra_ro: set[str], tracked) -> tuple[int, str, str]:
    try:
        cmds = split_commands(cmd)
    except ValueError:
        return 0, "", ""
    worst = (0, "", "")
    for c in cmds:
        r = classify_local(c, extra_ro, tracked)
        if r[0] > worst[0]:
            worst = r
    return worst


# ---------------------------------------------------------------------- hook
def project_root(start: str) -> str | None:
    d = os.path.realpath(start)
    while True:
        if os.path.isfile(os.path.join(d, "CLAUDE", "project.json")):
            return d
        up = os.path.dirname(d)
        if up == d:
            return None
        d = up


TRIGGER = re.compile(r"\b(ssh|autossh|mosh|scp|rsync|sftp|doctl|tofu|terraform|terragrunt|ansible|"
                     r"ansible-playbook|adb|cfgutil)\b")


def decide(data: dict) -> str | None:
    """Return an 'ask' reason, or None to allow."""
    if data.get("tool_name") != "Bash":
        return None
    cmd = (data.get("tool_input") or {}).get("command") or ""
    if not TRIGGER.search(cmd):
        return None
    cwd = data.get("cwd") or os.getcwd()
    root = project_root(os.environ.get("CLAUDE_PROJECT_DIR") or cwd)
    cfg: dict = {}
    if root:
        try:
            cfg = json.load(open(os.path.join(root, "CLAUDE", "project.json"), encoding="utf-8"))
        except Exception:
            cfg = {}
    rg = cfg.get("remote_guard") or {}
    if rg.get("enabled") is False:
        return None
    extra_ro = {str(x) for x in rg.get("read_only") or []}

    def tracked(path: str) -> bool:
        """A script the project tracks in git: reviewed, so Mike's 'run all scripts' applies."""
        import subprocess
        p = os.path.join(cwd, os.path.expanduser(path))
        try:
            r = subprocess.run(["git", "-C", os.path.dirname(p) or ".", "ls-files", "--error-unmatch",
                                os.path.basename(p)], capture_output=True, timeout=5)
            return r.returncode == 0
        except Exception:
            return False

    tier, where, part = classify_line(cmd, extra_ro, tracked)
    if not tier:
        return None
    on = f" on {where}" if where else ""
    return f"{LABEL[tier]}{on}: {part}\n{ADVICE[tier]}"


def main() -> int:
    try:
        reason = decide(json.load(sys.stdin))
    except Exception:   # a guard that errors would block every Bash call
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": "ask",
                                                 "permissionDecisionReason": reason}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
