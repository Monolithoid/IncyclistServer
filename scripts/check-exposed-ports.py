#!/usr/bin/env python3
"""Fails when a compose file exposes a container without a written reason.

Reported: a port published on 0.0.0.0 (always an error), a usual HTTP port published
outside 127.0.0.1 (it belongs behind the reverse proxy), another publication not listed
in `.exposed-ports.allow`, host network or PID namespace, privileged, cap_add, and a
mounted Docker socket. Allow-list lines: `<service> <port>[/proto]  # reason`.
Exit code 1 on any undeclared exposure. Needs PyYAML.
"""
import re, sys, pathlib, yaml

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".")
allow = set()
af = root / ".exposed-ports.allow"
if af.exists():
    for line in af.read_text().splitlines():
        line = line.split("#")[0].strip()
        if line:
            allow.add(" ".join(line.split()))

HTTP_PORTS = {"80", "443", "3000", "5000", "8000", "8080", "8081", "8443"}  # usual HTTP(S) ports
LOOP = ("127.0.0.1", "localhost", "::1", "[::1]")
files = [p for p in root.rglob("*.y*ml")
         if re.fullmatch(r"(docker-)?compose.*\.ya?ml", p.name)
         and not {"tests", "test", "node_modules", ".git"} & set(p.parts)]
bad = []

def host_ip(spec):
    """Listening IP of a port publication; empty = every interface."""
    s = str(spec)
    m = re.match(r"^\$\{[A-Z0-9_]+:-([^}]*)\}:", s)       # ${X_BIND_IP:-127.0.0.1}:...
    if m:
        return m.group(1)
    if re.match(r"^\$\{[A-Z0-9_]+(:\?[^}]*)?\}:", s):       # ${X_BIND_IP:?...}: explicit
        return "explicit"
    m = re.match(r"^(\[[0-9a-f:]+\]|\d+\.\d+\.\d+\.\d+|localhost):", s)
    return m.group(1) if m else ""

def container_port(spec):
    s = str(spec).split("/")[0]
    proto = str(spec).split("/")[1] if "/" in str(spec) else "tcp"
    last = re.sub(r"\}$", "", s.split(":")[-1])
    return f"{last}/{proto}"

def check(svc, key):
    if key not in allow and key.split("/")[0] not in allow:
        bad.append(key)

for f in files:
    try:
        data = yaml.safe_load(f.read_text()) or {}
    except Exception as e:
        print(f"{f}: unreadable YAML ({e})"); bad.append(str(f)); continue
    for name, svc in (data.get("services") or {}).items():
        if not isinstance(svc, dict):
            continue
        for p in svc.get("ports") or []:
            spec = p if not isinstance(p, dict) else \
                f"{p.get('host_ip','')}:{p.get('published','')}:{p.get('target')}/{p.get('protocol','tcp')}"
            if ":" not in str(spec).replace("${", ""):  # container port only: no fixed port published
                continue
            ip = host_ip(spec)
            if ip in LOOP:
                continue
            if ip in ("", "0.0.0.0", "::", "[::]"):
                print(f"{f}: [{name}] 0.0.0.0 is forbidden (written, implicit or default): {spec}")
                bad.append(f"{name} {container_port(spec)} 0.0.0.0")
                continue
            key = f"{name} {container_port(spec)}"
            cport = container_port(spec).split("/")[0]
            if cport in HTTP_PORTS and key not in allow:
                print(f"{f}: [{name}] likely an HTTP(S) service: use the reverse proxy "
                      f"(no `ports:`) or 127.0.0.1: {spec}")
                bad.append(key)
                continue
            if key not in allow:
                print(f"{f}: [{name}] port published on {ip} without declaration: {spec}")
                bad.append(key)
        for flag, val in (("network_mode", "host"), ("pid", "host"), ("privileged", True)):
            if svc.get(flag) == val:
                key = f"{name} {flag}={val if val is not True else 'true'}"
                if key not in allow:
                    print(f"{f}: [{name}] {flag}: {val}"); bad.append(key)
        if svc.get("cap_add"):
            key = f"{name} cap_add"
            if key not in allow:
                print(f"{f}: [{name}] cap_add: {svc['cap_add']}"); bad.append(key)
        for v in svc.get("volumes") or []:
            if "docker.sock" in str(v):
                key = f"{name} docker.sock"
                if key not in allow:
                    print(f"{f}: [{name}] Docker socket mounted"); bad.append(key)

if bad:
    print(f"\n{len(bad)} undeclared exposure(s). If intended, add it to "
          ".exposed-ports.allow with the reason; otherwise bind to 127.0.0.1 or drop `ports:`.")
    sys.exit(1)
print("No unjustified exposure.")
