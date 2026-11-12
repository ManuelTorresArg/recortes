"""Atajos globales de Cinnamon (gsettings). Solo biblioteca estándar: lo usa también install.sh.

    python3 -m recortes.keybindings install <lanzador> [tecla_captura] [tecla_fijar]
    python3 -m recortes.keybindings remove
Las teclas pueden venir en formato Qt ("Ctrl+Shift+A") o GTK ("<Primary><Shift>a").
"""
from __future__ import annotations

import ast
import shutil
import subprocess
import sys

BASE = "org.cinnamon.desktop.keybindings"
SCHEMA = BASE + ".custom-keybinding:/org/cinnamon/desktop/keybindings/custom-keybindings/{}/"
NAMES = {"capture": "Recortes: capturar", "pin": "Recortes: fijar portapapeles"}

_MODS = {"ctrl": "<Primary>", "control": "<Primary>", "shift": "<Shift>", "alt": "<Alt>",
         "meta": "<Super>", "super": "<Super>"}
_KEYS = {"space": "space", "esc": "Escape", "escape": "Escape", "return": "Return", "enter": "Return",
         "tab": "Tab", "print": "Print", "ins": "Insert", "del": "Delete", "pgup": "Page_Up",
         "pgdown": "Page_Down", "home": "Home", "end": "End"}


def to_gsettings(seq: str) -> str:
    """'Ctrl+Shift+A' -> '<Primary><Shift>a'; 'F1' -> 'F1'. Si ya viene en formato GTK, lo deja."""
    seq = seq.strip()
    if not seq or seq.startswith("<"):
        return seq
    parts = [p for p in seq.split("+") if p] or ["+"]
    *mods, key = parts
    out = "".join(_MODS.get(m.lower(), "") for m in mods)
    low = key.lower()
    if low in _KEYS:
        key = _KEYS[low]
    elif len(key) == 1:
        key = key.lower()
    return out + key


def is_cinnamon() -> bool:
    if not shutil.which("gsettings"):
        return False
    r = subprocess.run(["gsettings", "list-schemas"], capture_output=True, text=True)
    return BASE in r.stdout.split()


def _get(schema, key):
    out = subprocess.run(["gsettings", "get", schema, key], capture_output=True, text=True, check=True).stdout
    out = out.strip()
    if out.startswith("@as "):
        out = out[4:]
    return ast.literal_eval(out)


def _set(schema, key, value):
    subprocess.run(["gsettings", "set", schema, key, value], check=True)


def _ours(cid) -> bool:
    try:
        return "recortes" in _get(SCHEMA.format(cid), "command")
    except Exception:
        return False


def remove() -> list[str]:
    ids = _get(BASE, "custom-list")
    keep = [c for c in ids if not _ours(c)]
    for c in ids:
        if c not in keep:
            subprocess.run(["gsettings", "reset-recursively", SCHEMA.format(c)])
    _set(BASE, "custom-list", str(keep))
    return keep


def install(launcher: str, capture_key: str = "F1", pin_key: str = "F3") -> list[tuple[str, str]]:
    ids = remove()
    new, done, n = [], [], 0
    for cmd, key in (("capture", capture_key), ("pin", pin_key)):
        key = to_gsettings(key)
        if not key:
            continue
        while f"custom{n}" in ids or f"custom{n}" in new:
            n += 1
        cid = f"custom{n}"
        s = SCHEMA.format(cid)
        _set(s, "name", NAMES[cmd])
        _set(s, "command", f"{launcher} {cmd}")
        _set(s, "binding", str([key]))
        new.append(cid)
        done.append((key, NAMES[cmd]))
    _set(BASE, "custom-list", str(ids + new))
    return done


def main(argv: list[str]) -> int:
    if len(argv) >= 1 and argv[0] == "remove":
        remove()
        return 0
    if len(argv) >= 2 and argv[0] == "install":
        for key, name in install(*argv[1:4]):
            print(f"  {key:>4}  →  {name}")
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
