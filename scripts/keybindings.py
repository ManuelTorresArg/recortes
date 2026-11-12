#!/usr/bin/env python3
"""Registra/quita atajos globales de Cinnamon para Recortes.

Uso: keybindings.py install <lanzador> [tecla_captura] [tecla_fijar]
     keybindings.py remove
"""
import ast
import subprocess
import sys

BASE = "org.cinnamon.desktop.keybindings"
PATH = "/org/cinnamon/desktop/keybindings/custom-keybindings/{}/"
SCHEMA = BASE + ".custom-keybinding:" + PATH


def gget(schema, key):
    out = subprocess.run(["gsettings", "get", schema, key], capture_output=True, text=True, check=True).stdout
    out = out.strip()
    if out.startswith("@as "):
        out = out[4:]
    return ast.literal_eval(out)


def gset(schema, key, value):
    subprocess.run(["gsettings", "set", schema, key, value], check=True)


def ours(cid):
    try:
        return "recortes" in gget(SCHEMA.format(cid), "command")
    except Exception:
        return False


def remove():
    ids = gget(BASE, "custom-list")
    keep = [c for c in ids if not ours(c)]
    for c in ids:
        if c not in keep:
            subprocess.run(["gsettings", "reset-recursively", SCHEMA.format(c)])
    gset(BASE, "custom-list", str(keep))
    return keep


def install(launcher, cap_key="F1", pin_key="F3"):
    ids = remove()
    n = 0
    new = []
    for name, cmd, key in (("Recortes: capturar", f"{launcher} capture", cap_key),
                           ("Recortes: fijar portapapeles", f"{launcher} pin", pin_key)):
        while f"custom{n}" in ids or f"custom{n}" in new:
            n += 1
        cid = f"custom{n}"
        s = SCHEMA.format(cid)
        gset(s, "name", name)
        gset(s, "command", cmd)
        gset(s, "binding", str([key]))
        new.append(cid)
        print(f"  {key:>4}  →  {name}")
    gset(BASE, "custom-list", str(ids + new))


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "remove":
        remove()
    elif len(sys.argv) >= 3 and sys.argv[1] == "install":
        install(*sys.argv[2:5])
    else:
        sys.exit(__doc__)
