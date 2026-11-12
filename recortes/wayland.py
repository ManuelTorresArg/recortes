"""Soporte experimental para sesiones Wayland.

Estrategia: la ventana de la app corre sobre XWayland (QT_QPA_PLATFORM=xcb), lo que permite
posicionar el overlay y mantener los recortes fijados encima; la imagen de pantalla se pide
al portal de escritorio (org.freedesktop.portal.Screenshot), porque XWayland no puede leer
lo que dibujan las apps Wayland nativas.

NO probado en una sesión Wayland real; la ruta X11 no depende de este módulo.
"""
from __future__ import annotations

import logging
import os
import secrets
from pathlib import Path
from urllib.parse import unquote, urlparse

log = logging.getLogger("recortes")


def is_wayland() -> bool:
    return os.environ.get("XDG_SESSION_TYPE") == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))


def prefer_xwayland() -> None:
    """Debe llamarse antes de crear la QApplication."""
    if is_wayland() and "QT_QPA_PLATFORM" not in os.environ:
        os.environ["QT_QPA_PLATFORM"] = "xcb"


def portal_screenshot(timeout: float = 60.0) -> str | None:
    """Pide una captura completa al portal. Devuelve la ruta del PNG o None."""
    try:
        from jeepney import DBusAddress, MatchRule, message_bus, new_method_call
        from jeepney.io.blocking import Proxy, open_dbus_connection
    except ImportError:
        log.error("Wayland: falta el módulo jeepney (python3-jeepney)")
        return None
    portal = DBusAddress("/org/freedesktop/portal/desktop", bus_name="org.freedesktop.portal.Desktop",
                         interface="org.freedesktop.portal.Screenshot")
    try:
        with open_dbus_connection(bus="SESSION") as conn:
            token = "recortes_" + secrets.token_hex(6)
            sender = conn.unique_name.lstrip(":").replace(".", "_")
            handle = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"
            rule = MatchRule(type="signal", interface="org.freedesktop.portal.Request",
                             member="Response", path=handle)
            Proxy(message_bus, conn).AddMatch(rule)
            with conn.filter(rule) as queue:
                msg = new_method_call(portal, "Screenshot", "sa{sv}",
                                      ("", {"handle_token": ("s", token), "interactive": ("b", False)}))
                conn.send_and_get_reply(msg, timeout=timeout)
                signal = conn.recv_until_filtered(queue, timeout=timeout)
            code, results = signal.body
            if code != 0 or "uri" not in results:
                log.warning("Wayland: el portal rechazó la captura (código %s)", code)
                return None
            return unquote(urlparse(results["uri"][1]).path)
    except Exception:
        log.exception("Wayland: falló la captura vía portal")
        return None


def discard_portal_file(path: str) -> None:
    """El portal guarda un archivo propio (a veces en ~/Imágenes); ya lo cargamos, así que se borra."""
    try:
        Path(path).unlink()
    except OSError:
        pass
