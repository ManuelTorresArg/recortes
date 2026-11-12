"""Diálogo de configuración."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QGroupBox, QHBoxLayout, QKeySequenceEdit, QLabel, QLineEdit, QPushButton,
                               QSpinBox, QVBoxLayout, QWidget)

from . import keybindings, ocr
from .config import FORMATS, Config, autostart_enabled, launcher_command, set_autostart

log = logging.getLogger("recortes")


class SettingsDialog(QDialog):
    def __init__(self, config: Config, parent=None):
        super().__init__(parent)
        self.config = config
        self.setWindowTitle("Recortes — Configuración")
        self.setMinimumWidth(460)
        root = QVBoxLayout(self)

        # Guardado
        box = QGroupBox("Guardado")
        form = QFormLayout(box)
        self.save_dir = QLineEdit(config.get("save_dir"))
        self.save_dir.setPlaceholderText(str(config.save_dir()))
        browse = QPushButton("Elegir…")
        browse.clicked.connect(self._browse)
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.save_dir)
        h.addWidget(browse)
        form.addRow("Carpeta:", row)
        self.format = QComboBox()
        self.format.addItems([f.upper() for f in FORMATS])
        self.format.setCurrentIndex(max(0, FORMATS.index(config.get("format")) if config.get("format") in FORMATS else 0))
        form.addRow("Formato por defecto:", self.format)
        root.addWidget(box)

        # Historial
        box = QGroupBox("Historial")
        form = QFormLayout(box)
        self.history_enabled = QCheckBox("Guardar historial de recortes")
        self.history_enabled.setChecked(config.get("history_enabled"))
        form.addRow(self.history_enabled)
        self.history_max = QSpinBox()
        self.history_max.setRange(1, 500)
        self.history_max.setValue(config.get("history_max"))
        form.addRow("Cantidad máxima:", self.history_max)
        note = QLabel("Se guarda en ~/.local/share/recortes/history (solo tu usuario puede leerlo). "
                      "Desactivalo si capturás datos sensibles.")
        note.setWordWrap(True)
        note.setStyleSheet("color: gray;")
        form.addRow(note)
        root.addWidget(box)

        # OCR
        box = QGroupBox("OCR (extraer texto)")
        form = QFormLayout(box)
        self.ocr_langs = QLineEdit(config.get("ocr_langs"))
        form.addRow("Idiomas:", self.ocr_langs)
        if ocr.tesseract_path():
            status = "Idiomas instalados: " + (", ".join(ocr.available_langs()) or "ninguno")
        else:
            status = f"Tesseract no está instalado: {ocr.INSTALL_HINT}"
        lbl = QLabel(status)
        lbl.setWordWrap(True)
        lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lbl.setStyleSheet("color: gray;")
        form.addRow(lbl)
        root.addWidget(box)

        # Atajos y sesión
        box = QGroupBox("Atajos y sesión")
        form = QFormLayout(box)
        self.cinnamon = keybindings.is_cinnamon()
        self.capture_key = QKeySequenceEdit(QKeySequence(config.get("capture_key")))
        self.pin_key = QKeySequenceEdit(QKeySequence(config.get("pin_key")))
        for edit in (self.capture_key, self.pin_key):
            edit.setMaximumSequenceLength(1)
            edit.setEnabled(self.cinnamon)
        form.addRow("Capturar:", self.capture_key)
        form.addRow("Fijar portapapeles:", self.pin_key)
        if not self.cinnamon:
            lbl = QLabel(f"Fuera de Cinnamon, asigná a mano «{launcher_command()} capture» y «… pin».")
            lbl.setWordWrap(True)
            form.addRow(lbl)
        self.autostart = QCheckBox("Iniciar Recortes al iniciar sesión")
        self.autostart.setChecked(autostart_enabled())
        form.addRow(self.autostart)
        root.addWidget(box)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Guardar")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Carpeta de guardado", str(self.config.save_dir()))
        if d:
            self.save_dir.setText(d)

    def accept(self):
        c = self.config
        if c.get("save_dir") != self.save_dir.text().strip():
            c.set("last_dir", "")  # la carpeta elegida pasa a mandar sobre la última usada
        c.set("save_dir", self.save_dir.text().strip())
        c.set("format", FORMATS[self.format.currentIndex()])
        c.set("history_enabled", self.history_enabled.isChecked())
        c.set("history_max", self.history_max.value())
        c.set("ocr_langs", self.ocr_langs.text().strip() or "spa+eng")
        set_autostart(self.autostart.isChecked())
        if self.cinnamon:
            cap = self.capture_key.keySequence().toString()
            pin = self.pin_key.keySequence().toString()
            if (cap, pin) != (c.get("capture_key"), c.get("pin_key")):
                try:
                    keybindings.install(launcher_command(), cap, pin)
                    c.set("capture_key", cap)
                    c.set("pin_key", pin)
                except Exception:
                    log.exception("No se pudieron registrar los atajos")
        super().accept()
