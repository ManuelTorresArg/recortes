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

from datetime import datetime

from PySide6.QtCore import QEvent, QLibraryInfo, QLocale, QPoint, QRect, QTimer, QTranslator
from PySide6.QtGui import QCursor, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import wayland
from .capture import CaptureOverlay, grab_desktop
from .config import Config
from .history import History
from .ocr import OcrJob
from .pin import PinWindow
from .settings_dialog import SettingsDialog
from .utils import app_icon, save_pixmap, text_to_pixmap

SERVER_NAME = f"recortes-{os.getuid()}"
COMMANDS = ("capture", "pin", "close-pins", "settings", "quit")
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
        self.config = Config()
        self.history = History(self.config)
        self.pins: list[PinWindow] = []
        self.overlay: CaptureOverlay | None = None
        self.ocr_jobs: list[OcrJob] = []
        self.settings_dialog: SettingsDialog | None = None

        self.server = QLocalServer()
        self.server.newConnection.connect(self._on_connection)
        if not self.server.listen(SERVER_NAME):
            QLocalServer.removeServer(SERVER_NAME)  # socket huérfano de una ejecución anterior
            self.server.listen(SERVER_NAME)

        self.tray = QSystemTrayIcon(app_icon())
        self.tray.setToolTip("Recortes")
        self.menu = menu = QMenu()
        menu.addAction("Capturar", lambda: self.capture(delay=250))
        menu.addAction("Fijar portapapeles", self.pin_clipboard)
        self.history_menu = menu.addMenu("Historial")
        self.history_menu.aboutToShow.connect(self._fill_history_menu)
        menu.addAction("Cerrar todos los fijados", self.close_pins)
        menu.addSeparator()
        menu.addAction("Configuración…", self.open_settings)
        menu.addAction("Salir", app.quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray)
        self.tray.show()

    def shutdown(self):
        """Libera ventanas y recursos Qt en orden, antes de destruir la QApplication."""
        if self.overlay is not None:
            self.overlay.releaseKeyboard()
            self.overlay.close()
            self.overlay = None
        self.close_pins()
        if self.settings_dialog is not None:
            self.settings_dialog.close()
        for job in list(self.ocr_jobs):
            if job.proc is not None:
                job.proc.kill()
                job.proc.waitForFinished(1000)
        self.ocr_jobs.clear()
        self.server.close()
        self.tray.hide()
        self.tray.setContextMenu(None)
        self.tray.deleteLater()
        self.menu.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def notify(self, text: str, warning: bool = False, ms: int = 3000):
        icon = QSystemTrayIcon.MessageIcon.Warning if warning else QSystemTrayIcon.MessageIcon.Information
        self.tray.showMessage("Recortes", text, icon, ms)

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
        elif cmd == "settings":
            self.open_settings()
        elif cmd == "quit":
            self.app.quit()

    def _on_tray(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.capture(delay=250)

    # --- captura ----------------------------------------------------------
    def capture(self, delay: int = 0):
        if self.overlay is not None:
            return
        QTimer.singleShot(delay, self._do_capture)

    def _do_capture(self):
        if self.overlay is not None:
            return
        ov = CaptureOverlay(grab_desktop(), history_rects=self.history.rects())
        ov.pinRequested.connect(self.pin)
        ov.saveRequested.connect(self._save)
        ov.ocrRequested.connect(self.run_ocr)
        ov.captured.connect(self.history.add)
        ov.finished.connect(self._overlay_done)
        self.overlay = ov
        ov.start()

    def _overlay_done(self):
        self.overlay = None

    def _save(self, pm: QPixmap):
        path = save_pixmap(pm, None, self.config)
        if path:
            self.notify(f"Guardado en {path}", ms=2500)

    # --- fijados ----------------------------------------------------------
    def pin(self, pm: QPixmap, pos: QPoint):
        w = PinWindow(pm, pos, self.config)
        w.closed.connect(lambda win: self.pins.remove(win) if win in self.pins else None)
        w.closeAllRequested.connect(self.close_pins)
        w.annotateRequested.connect(self.annotate_pin)
        w.ocrRequested.connect(self.run_ocr)
        self.pins.append(w)
        w.show()
        w.activateWindow()
        return w

    def pin_clipboard(self):
        cb = QApplication.clipboard()
        md = cb.mimeData()
        if md is not None and md.hasImage() and not cb.image().isNull():
            pm = QPixmap.fromImage(cb.image())
        elif md is not None and md.hasText() and md.text().strip():
            pm = text_to_pixmap(md.text())
        else:
            self.notify("El portapapeles no tiene imagen ni texto.", ms=2000)
            return
        size = pm.deviceIndependentSize().toSize()
        self.pin(pm, QCursor.pos() - QPoint(size.width() // 2, size.height() // 2))

    def close_pins(self):
        for w in list(self.pins):
            w.close()

    def annotate_pin(self, pin: PinWindow):
        """Abre el editor sobre un recorte fijado (a zoom 100%, dentro de la pantalla)."""
        if self.overlay is not None:
            return
        pin.set_pixmap(pin.pixmap)
        virt = QRect()
        for s in QGuiApplication.screens():
            virt = virt.united(s.geometry())
        rect = QRect(pin.pos(), pin.base_size)
        rect.moveLeft(max(virt.left(), min(rect.left(), virt.right() + 1 - rect.width())))
        rect.moveTop(max(virt.top(), min(rect.top(), virt.bottom() + 1 - rect.height())))
        pin.move(rect.topLeft())
        pin.hide()
        QTimer.singleShot(150, lambda: self._do_annotate(pin, rect.intersected(virt)))

    def _do_annotate(self, pin: PinWindow, rect: QRect):
        shot = grab_desktop()
        p = QPainter(shot.pixmap)
        p.drawPixmap(rect.translated(-shot.geometry.topLeft()), pin.pixmap)
        p.end()
        ov = CaptureOverlay(shot, fixed=rect)
        ov.editFinished.connect(pin.set_pixmap)

        def done():
            self._overlay_done()
            pin.show()
            pin.activateWindow()
        ov.finished.connect(done)
        self.overlay = ov
        ov.start()

    # --- OCR --------------------------------------------------------------
    def run_ocr(self, pm: QPixmap):
        job = OcrJob(pm, self.config.get("ocr_langs"))
        self.ocr_jobs.append(job)

        def finished(text: str):
            self.ocr_jobs.remove(job)
            if not text.strip():
                self.notify("No se encontró texto en el recorte.")
                return
            QApplication.clipboard().setText(text)
            preview = text if len(text) <= 120 else text[:117] + "…"
            self.notify(f"Texto copiado al portapapeles:\n{preview}", ms=4000)

        def failed(msg: str):
            self.ocr_jobs.remove(job)
            log.warning("OCR: %s", msg)
            self.notify(msg, warning=True, ms=6000)

        job.finished.connect(finished)
        job.failed.connect(failed)
        job.start()

    # --- historial y configuración -------------------------------------------
    def _fill_history_menu(self):
        m = self.history_menu
        m.clear()
        entries = self.history.entries()[:12]
        if not self.history.enabled:
            m.addAction("(historial desactivado)").setEnabled(False)
        elif not entries:
            m.addAction("(vacío)").setEnabled(False)
        for e in entries:
            label = f"{datetime.fromtimestamp(e['time']):%d/%m %H:%M:%S}   {e['rect'].width()}×{e['rect'].height()}"
            m.addAction(QIcon(e["path"]), label, lambda e=e: self.pin_history(e))
        m.addSeparator()
        m.addAction("Borrar historial", self._clear_history)

    def pin_history(self, entry: dict):
        pm = QPixmap(entry["path"])
        if not pm.isNull():
            self.pin(pm, entry["rect"].topLeft())

    def _clear_history(self):
        self.history.clear()
        self.notify("Historial borrado.", ms=2000)

    def open_settings(self):
        if self.settings_dialog is not None:
            self.settings_dialog.raise_()
            self.settings_dialog.activateWindow()
            return
        self.settings_dialog = SettingsDialog(self.config)
        self.settings_dialog.finished.connect(lambda _: setattr(self, "settings_dialog", None))
        self.settings_dialog.show()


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
                        help="capture: capturar | pin: fijar el portapapeles | close-pins | settings | quit. "
                             "Sin comando inicia el proceso residente.")
    args = parser.parse_args(argv)

    signal.signal(signal.SIGINT, signal.SIG_DFL)
    wayland.prefer_xwayland()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("recortes")
    app.setQuitOnLastWindowClosed(False)
    translator = QTranslator(app)  # diálogos estándar de Qt (archivo, colores) en el idioma del sistema
    if translator.load(QLocale.system(), "qtbase", "_", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)

    if send_command(args.command or "noop"):
        return 0  # ya había una instancia: el comando se le envió
    if args.command == "quit":
        return 0

    setup_logging()
    controller = Recortes(app)
    install_excepthook(controller)
    log.info("Recortes iniciado (pid %s, sesión %s)", os.getpid(),
             "wayland (experimental)" if wayland.is_wayland() else "x11")
    if args.command:
        QTimer.singleShot(0, lambda: controller.run(args.command))
    app.aboutToQuit.connect(controller.shutdown)
    code = app.exec()
    del controller
    return code
