from typing import List, Optional

from PyQt5.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont
from PyQt5.QtWidgets import (
    QAction, QApplication, QFileDialog, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton,
    QStatusBar, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..config import ConfigManager
from ..scanner import (
    ESSENTIAL_EXES, ExeInfo, ProjectInfo,
    copy_zips, run_fechamento, scan,
)
from ..version_reader import normalize_version

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SCAN_INTERVAL_MS = 5 * 60 * 1000   # 5 minutes

# Column indices
COL_PASTA = 0
COL_STATUS = 1
COL_FV_EXP = 2
COL_PV_EXP = 3
# Exe columns start at 4; two columns per exe (FV, PV)
COL_EXE_START = 4
COL_FECH_LOCAL = COL_EXE_START + len(ESSENTIAL_EXES) * 2
COL_FECH_CLOUD = COL_FECH_LOCAL + 1
COL_COPY_LOCAL = COL_FECH_CLOUD + 1
COL_COPY_CLOUD = COL_COPY_LOCAL + 1
TOTAL_COLS = COL_COPY_CLOUD + 1

# Exe short names for column headers
_EXE_LABELS = ["Autcom", "AutcomTinta", "libAutban", "libAuttin"]

HEADER_LABELS = (
    ["Pasta", "Status", "FV Esperado", "PV Esperado"]
    + [f"{lbl}\n{sub}" for lbl in _EXE_LABELS for sub in ("FileVersion", "ProductVersion")]
    + ["Fech.\nLocal", "Fech.\nCloud", "Copiar\nLocal", "Copiar\nCloud"]
)

# Colors
C_OK = QColor(180, 235, 180)
C_NOK = QColor(255, 190, 190)
C_MISSING = QColor(220, 220, 220)
C_ZIPPED = QColor(255, 230, 160)

# EXE → (fv_col, pv_col)
_EXE_COLS = {
    exe: (COL_EXE_START + i * 2, COL_EXE_START + i * 2 + 1)
    for i, exe in enumerate(ESSENTIAL_EXES)
}


# ---------------------------------------------------------------------------
# Background scan worker
# ---------------------------------------------------------------------------

class ScanWorker(QThread):
    done = pyqtSignal(list)

    def __init__(self, base_dir: str):
        super().__init__()
        self.base_dir = base_dir

    def run(self):
        self.done.emit(scan(self.base_dir))


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = ConfigManager()
        self.projects: List[ProjectInfo] = []
        self._worker: Optional[ScanWorker] = None
        self._remaining_secs = SCAN_INTERVAL_MS // 1000

        self._build_ui()
        self._build_timers()

        if self.cfg.base_dir:
            self._start_scan()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        self.setWindowTitle("Varredura de Projetos")
        self.setMinimumSize(1500, 500)

        root = QWidget()
        self.setCentralWidget(root)
        vbox = QVBoxLayout(root)
        vbox.setContentsMargins(8, 8, 8, 8)
        vbox.setSpacing(6)

        # --- toolbar ---
        hbox = QHBoxLayout()

        hbox.addWidget(QLabel("Diretório Base:"))
        self._dir_edit = QLineEdit(self.cfg.base_dir)
        self._dir_edit.setReadOnly(True)
        hbox.addWidget(self._dir_edit, 1)

        btn_browse = QPushButton("Selecionar...")
        btn_browse.clicked.connect(self._browse_dir)
        hbox.addWidget(btn_browse)

        btn_cfg = QPushButton("Configurações")
        btn_cfg.clicked.connect(self._open_config)
        hbox.addWidget(btn_cfg)

        btn_scan = QPushButton("Varrer Agora")
        btn_scan.setStyleSheet("font-weight: bold;")
        btn_scan.clicked.connect(self._start_scan)
        hbox.addWidget(btn_scan)

        self._countdown = QLabel("Próxima varredura: --:--")
        hbox.addWidget(self._countdown)

        vbox.addLayout(hbox)

        # --- table ---
        self._table = QTableWidget(0, TOTAL_COLS)
        self._table.setHorizontalHeaderLabels(HEADER_LABELS)
        self._table.verticalHeader().setVisible(False)
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QTableWidget.SelectRows)
        self._table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._table.horizontalHeader().setDefaultSectionSize(100)
        self._table.horizontalHeader().setSectionResizeMode(COL_PASTA, QHeaderView.ResizeToContents)

        vbox.addWidget(self._table)

        # --- status bar ---
        self._status = QStatusBar()
        self.setStatusBar(self._status)
        self._status.showMessage("Pronto. Configure o Diretório Base para começar.")

    # ------------------------------------------------------------------
    # Timers
    # ------------------------------------------------------------------

    def _build_timers(self):
        self._scan_timer = QTimer(self)
        self._scan_timer.timeout.connect(self._start_scan)
        self._scan_timer.start(SCAN_INTERVAL_MS)

        self._tick = QTimer(self)
        self._tick.timeout.connect(self._tick_countdown)
        self._tick.start(1000)

    def _tick_countdown(self):
        if self._remaining_secs > 0:
            self._remaining_secs -= 1
        m, s = divmod(self._remaining_secs, 60)
        self._countdown.setText(f"Próxima varredura: {m:02d}:{s:02d}")

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _browse_dir(self):
        path = QFileDialog.getExistingDirectory(self, "Selecionar Diretório Base", self.cfg.base_dir)
        if path:
            self.cfg.base_dir = path
            self._dir_edit.setText(path)
            self._start_scan()

    def _open_config(self):
        from .config_dialog import ConfigDialog
        dlg = ConfigDialog(self.cfg, self)
        if dlg.exec_():
            self._dir_edit.setText(self.cfg.base_dir)
            self._refresh_button_states()

    def _start_scan(self):
        if not self.cfg.base_dir:
            self._status.showMessage("Diretório Base não configurado.")
            return
        if self._worker and self._worker.isRunning():
            return

        self._status.showMessage("Varrendo diretório...")
        self._remaining_secs = SCAN_INTERVAL_MS // 1000

        self._worker = ScanWorker(self.cfg.base_dir)
        self._worker.done.connect(self._on_scan_done)
        self._worker.start()

    def _on_scan_done(self, projects: List[ProjectInfo]):
        self.projects = projects
        self._populate_table()
        n = len(projects)
        self._status.showMessage(f"Varredura concluída — {n} projeto(s) encontrado(s).")

    # ------------------------------------------------------------------
    # Table population
    # ------------------------------------------------------------------

    def _populate_table(self):
        self._table.setRowCount(0)
        for p in self.projects:
            self._add_row(p)
        self._table.resizeColumnsToContents()

    def _item(self, text: str, bg: Optional[QColor] = None, bold: bool = False) -> QTableWidgetItem:
        it = QTableWidgetItem(str(text))
        it.setTextAlignment(Qt.AlignCenter)
        if bg:
            it.setBackground(bg)
        if bold:
            f = it.font()
            f.setBold(True)
            it.setFont(f)
        return it

    def _version_bg(self, actual: Optional[str], expected: Optional[str]) -> QColor:
        if actual is None:
            return C_MISSING
        if expected and normalize_version(actual) == normalize_version(expected):
            return C_OK
        return C_NOK

    def _add_row(self, p: ProjectInfo):
        row = self._table.rowCount()
        self._table.insertRow(row)
        self._table.setRowHeight(row, 34)

        self._table.setItem(row, COL_PASTA, self._item(p.folder_name))

        status_txt = "Zipado" if p.is_zipped else "Normal"
        self._table.setItem(row, COL_STATUS, self._item(status_txt, C_ZIPPED if p.is_zipped else None))

        self._table.setItem(row, COL_FV_EXP, self._item(p.expected_fv or "--"))
        self._table.setItem(row, COL_PV_EXP, self._item(p.expected_pv or "--"))

        for exe, (fv_col, pv_col) in _EXE_COLS.items():
            info: ExeInfo = p.exe_info.get(exe, ExeInfo())
            if not info.found:
                self._table.setItem(row, fv_col, self._item("N/A", C_MISSING))
                self._table.setItem(row, pv_col, self._item("N/A", C_MISSING))
            else:
                fv_bg = self._version_bg(info.file_version, p.expected_fv)
                pv_bg = self._version_bg(info.product_version, p.expected_pv)
                self._table.setItem(row, fv_col, self._item(info.file_version or "--", fv_bg))
                self._table.setItem(row, pv_col, self._item(info.product_version or "--", pv_bg))

        # Button: Fechamento Local
        btn_fl = QPushButton("Fechar Local")
        btn_fl.setEnabled(p.has_local_bat)
        btn_fl.clicked.connect(lambda _checked, proj=p: self._do_fechamento(proj, "local"))
        self._table.setCellWidget(row, COL_FECH_LOCAL, btn_fl)

        # Button: Fechamento Cloud
        btn_fc = QPushButton("Fechar Cloud")
        btn_fc.setEnabled(p.has_cloud_bat)
        btn_fc.clicked.connect(lambda _checked, proj=p: self._do_fechamento(proj, "cloud"))
        self._table.setCellWidget(row, COL_FECH_CLOUD, btn_fc)

        # Button: Copiar Local
        btn_cl = QPushButton("Copiar Local")
        btn_cl.setEnabled(bool(self.cfg.copy_local_dest))
        btn_cl.clicked.connect(lambda _checked, proj=p: self._do_copy(proj, "local"))
        self._table.setCellWidget(row, COL_COPY_LOCAL, btn_cl)

        # Button: Copiar Cloud
        btn_cc = QPushButton("Copiar Cloud")
        btn_cc.setEnabled(bool(self.cfg.copy_cloud_dest))
        btn_cc.clicked.connect(lambda _checked, proj=p: self._do_copy(proj, "cloud"))
        self._table.setCellWidget(row, COL_COPY_CLOUD, btn_cc)

    def _refresh_button_states(self):
        """Re-enable/disable copy buttons based on current config."""
        for row in range(self._table.rowCount()):
            w_cl = self._table.cellWidget(row, COL_COPY_LOCAL)
            w_cc = self._table.cellWidget(row, COL_COPY_CLOUD)
            if w_cl:
                w_cl.setEnabled(bool(self.cfg.copy_local_dest))
            if w_cc:
                w_cc.setEnabled(bool(self.cfg.copy_cloud_dest))

    # ------------------------------------------------------------------
    # Button handlers
    # ------------------------------------------------------------------

    def _do_fechamento(self, project: ProjectInfo, bat_type: str):
        ok, msg = run_fechamento(project, bat_type)
        if ok:
            self._status.showMessage(f"[{project.folder_name}] {msg}")
        else:
            QMessageBox.warning(self, "Fechamento", f"Erro ao executar fechamento:\n\n{msg}")

    def _do_copy(self, project: ProjectInfo, copy_type: str):
        dest = self.cfg.copy_local_dest if copy_type == "local" else self.cfg.copy_cloud_dest
        ok, msg = copy_zips(project, dest, copy_type)
        if ok:
            QMessageBox.information(self, "Cópia concluída", msg)
        else:
            QMessageBox.warning(self, "Falha na cópia", msg)
