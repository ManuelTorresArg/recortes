"""Proceso residente: ícono en bandeja, IPC de instancia única y coordinación."""
from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import time
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QPoint, QTimer
from PySide6.QtGui import QCursor, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .capture import CaptureOverlay, grab_desktop
from .pin import PinWindow
from .utils import app_icon, save_pixmap, text_to_pixmap

SERVER_NAME = f"recortes-{os.getuid()}"
COMMANDS = ("capture", "pin", "close-pins", "quit")
LOG_FILE = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state")) / "recortes" / "recortes.log"
log = logging.getLogger("recortes")


def setup_logging() -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)


def install_excepthook(controller: "Recortes") -> None:
    """Evita que una excepción no atrapada cierre el proceso.

    Una excepción no manejada en un slot puede abortar la app (PyQt6) o dejar estado roto; perdería
    los recortes fijados y el portapapeles (en X11 lo mantiene el proceso que copió).
    """
    last_notice = [0.0]

    def hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        log.error("Excepción no manejada:\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))
        # Si falló algo durante la captura, liberar teclado y pantalla sí o sí.
        overlay = controller.overlay
        if overlay is not None:
            controller.overlay = None
            try:
                overlay.releaseKeyboard()
                overlay.close()
            except Exception:
                log.exception("No se pudo cerrar el overlay")
        now = time.monotonic()
        if now - last_notice[0] > 10:
            last_notice[0] = now
            try:
                controller.tray.showMessage("Recortes", f"Ocurrió un error. Detalle en {LOG_FILE}",
                                            QSystemTrayIcon.MessageIcon.Warning, 4000)
            except Exception:
                pass

    sys.excepthook = hook


class Recortes:
    def __init__(self, app: QApplication):
        self.app = app
        self.pins: list[PinWindow] = []
        self.overlay: CaptureOverlay | None = None

        self.server = QLocalServer()
        self.server.newConnection.connect(self._on_connection)
        if not self.server.listen(SERVER_NAME):
            QLocalServer.removeServer(SERVER_NAME)  # socket huérfano de una ejecución anterior
            self.server.listen(SERVER_NAME)

        self.tray = QSystemTrayIcon(app_icon())
        self.tray.setToolTip("Recortes")
        menu = QMenu()
        menu.addAction("Capturar", lambda: self.capture(delay=250))
        menu.addAction("Fijar portapapeles", self.pin_clipboard)
        menu.addAction("Cerrar todos los fijados", self.close_pins)
        menu.addSeparator()
        menu.addAction("Salir", app.quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray)
        self.tray.show()

    # --- IPC --------------------------------------------------------------
    def _on_connection(self):
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            sock.readyRead.connect(lambda s=sock: self._on_message(s))
            sock.disconnected.connect(sock.deleteLater)

    def _on_message(self, sock: QLocalSocket):
        cmd = sock.readAll().data().decode(errors="ignore").strip()
        self.run(cmd)

    def run(self, cmd: str):
        if cmd == "capture":
            self.capture()
        elif cmd == "pin":
            self.pin_clipboard()
        elif cmd == "close-pins":
            self.close_pins()
        elif cmd == "quit":
            self.app.quit()

    def _on_tray(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.capture(delay=250)

    # --- acciones ---------------------------------------------------------
    def capture(self, delay: int = 0):
        if self.overlay is not None:
            return
        QTimer.singleShot(delay, self._do_capture)

    def _do_capture(self):
        if self.overlay is not None:
            return
        self.overlay = CaptureOverlay(grab_desktop())
        self.overlay.pinRequested.connect(self.pin)
        self.overlay.saveRequested.connect(self._save)
        self.overlay.finished.connect(self._overlay_done)
        self.overlay.start()

    def _overlay_done(self):
        self.overlay = None

    def _save(self, pm: QPixmap):
        path = save_pixmap(pm)
        if path:
            self.tray.showMessage("Recortes", f"Guardado en {path}", app_icon(), 2500)

    def pin(self, pm: QPixmap, pos: QPoint):
        w = PinWindow(pm, pos)
        w.closed.connect(lambda win: self.pins.remove(win) if win in self.pins else None)
        w.closeAllRequested.connect(self.close_pins)
        self.pins.append(w)
        w.show()
        w.activateWindow()

    def pin_clipboard(self):
        cb = QApplication.clipboard()
        md = cb.mimeData()
        if md is not None and md.hasImage() and not cb.image().isNull():
            pm = QPixmap.fromImage(cb.image())
        elif md is not None and md.hasText() and md.text().strip():
            pm = text_to_pixmap(md.text())
        else:
            self.tray.showMessage("Recortes", "El portapapeles no tiene imagen ni texto.", app_icon(), 2000)
            return
        size = pm.deviceIndependentSize().toSize()
        self.pin(pm, QCursor.pos() - QPoint(size.width() // 2, size.height() // 2))

    def close_pins(self):
        for w in list(self.pins):
            w.close()


def send_command(cmd: str) -> bool:
    sock = QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if not sock.waitForConnected(500):
        return False
    sock.write(cmd.encode())
    sock.flush()
    sock.waitForBytesWritten(500)
    sock.disconnectFromServer()
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="recortes", description="Recortes de pantalla al estilo Snipaste.")
    parser.add_argument("command", nargs="?", choices=COMMANDS,
                        help="capture: capturar | pin: fijar el portapapeles | close-pins | quit. "
                             "Sin comando inicia el proceso residente.")
    args = parser.parse_args(argv)

    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QApplication(sys.argv[:1])
    app.setApplicationName("recortes")
    app.setQuitOnLastWindowClosed(False)

    if send_command(args.command or "noop"):
        return 0  # ya había una instancia: el comando se le envió
    if args.command == "quit":
        return 0

    setup_logging()
    controller = Recortes(app)
    install_excepthook(controller)
    log.info("Recortes iniciado (pid %s)", os.getpid())
    if args.command:
        QTimer.singleShot(0, lambda: controller.run(args.command))
    return app.exec()
