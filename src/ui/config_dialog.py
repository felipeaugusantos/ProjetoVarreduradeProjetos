from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
)
from ..config import ConfigManager


class ConfigDialog(QDialog):
    def __init__(self, config: ConfigManager, parent=None):
        super().__init__(parent)
        self.config = config
        self.setWindowTitle("Configurações")
        self.setMinimumWidth(520)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(8)

        self.base_edit = self._path_row(form, "Diretório Base dos Projetos:", self.config.base_dir)
        self.local_edit = self._path_row(form, "Destino — Copiar Local:", self.config.copy_local_dest)
        self.cloud_edit = self._path_row(form, "Destino — Copiar Cloud:", self.config.copy_cloud_dest)

        layout.addLayout(form)
        layout.addSpacing(8)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _path_row(self, form: QFormLayout, label: str, current: str) -> QLineEdit:
        edit = QLineEdit(current)
        btn = QPushButton("...")
        btn.setFixedWidth(32)
        btn.clicked.connect(lambda: self._browse(edit))
        row = QHBoxLayout()
        row.addWidget(edit)
        row.addWidget(btn)
        form.addRow(QLabel(label), row)
        return edit

    def _browse(self, edit: QLineEdit):
        path = QFileDialog.getExistingDirectory(self, "Selecionar Pasta", edit.text())
        if path:
            edit.setText(path)

    def _accept(self):
        self.config.base_dir = self.base_edit.text().strip()
        self.config.copy_local_dest = self.local_edit.text().strip()
        self.config.copy_cloud_dest = self.cloud_edit.text().strip()
        self.accept()
