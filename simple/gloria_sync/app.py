"""Gloria Sync: light-mode window. Auto sync every 5 minutes plus a 'Sync now' button."""
import json
import sys
from pathlib import Path

from PySide6.QtCore import QThread, QTimer, Signal, Qt
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QLabel, QListWidget, QMainWindow,
    QMessageBox, QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

from .engine import sync_once

APP_DIR = Path.home() / ".gloria-sync"
CONFIG = APP_DIR / "config.json"
STATE = APP_DIR / "sync_state.json"
AUTO_MINUTES = 5

LIGHT_STYLE = """
QMainWindow, QWidget { background: #ffffff; color: #1f2933; font-size: 14px; }
QPushButton { background: #f1f5f9; border: 1px solid #cbd5e1; border-radius: 6px; padding: 8px 14px; }
QPushButton:hover { background: #e2e8f0; }
QPushButton#primary { background: #2563eb; color: #ffffff; border: none; font-weight: bold; }
QPushButton#primary:hover { background: #1d4ed8; }
QPushButton:disabled { color: #94a3b8; }
QListWidget { background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 6px; }
QProgressBar { border: 1px solid #cbd5e1; border-radius: 6px; text-align: center; background: #f8fafc; }
QProgressBar::chunk { background: #2563eb; border-radius: 6px; }
QLabel#title { font-size: 20px; font-weight: bold; }
QLabel#status { color: #475569; }
"""


def load_config() -> dict:
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"sources": [], "destination": ""}


def save_config(cfg: dict) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(cfg, indent=1, ensure_ascii=False), encoding="utf-8")


class SyncWorker(QThread):
    progress = Signal(int, int, str)
    done = Signal(object)

    def __init__(self, sources, destination):
        super().__init__()
        self.sources = sources
        self.destination = destination

    def run(self):
        result = sync_once(
            self.sources,
            Path(self.destination),
            STATE,
            progress=lambda d, t, n: self.progress.emit(d, t, n),
        )
        self.done.emit(result)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        self.worker = None
        self.setWindowTitle("Gloria Sync")
        self.resize(640, 520)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        title = QLabel("Gloria Sync")
        title.setObjectName("title")
        layout.addWidget(title)

        layout.addWidget(QLabel("Folders to sync:"))
        self.list = QListWidget()
        self.list.addItems(self.cfg["sources"])
        layout.addWidget(self.list)

        row = QHBoxLayout()
        add_btn = QPushButton("Add folder")
        add_btn.clicked.connect(self.add_folder)
        remove_btn = QPushButton("Remove")
        remove_btn.clicked.connect(self.remove_folder)
        row.addWidget(add_btn)
        row.addWidget(remove_btn)
        row.addStretch()
        layout.addLayout(row)

        layout.addWidget(QLabel("Send to (Google Drive folder on this computer):"))
        dest_row = QHBoxLayout()
        self.dest_label = QLabel(self.cfg["destination"] or "Not chosen")
        self.dest_label.setWordWrap(True)
        dest_btn = QPushButton("Choose")
        dest_btn.clicked.connect(self.choose_destination)
        dest_row.addWidget(self.dest_label, 1)
        dest_row.addWidget(dest_btn)
        layout.addLayout(dest_row)

        self.bar = QProgressBar()
        self.bar.setValue(0)
        layout.addWidget(self.bar)

        self.status = QLabel("Ready")
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.sync_btn = QPushButton("Sync now")
        self.sync_btn.setObjectName("primary")
        self.sync_btn.clicked.connect(self.sync_now)
        layout.addWidget(self.sync_btn)

        self.setCentralWidget(root)
        self.setStyleSheet(LIGHT_STYLE)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.sync_now)
        self.timer.start(AUTO_MINUTES * 60 * 1000)

    def add_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Choose a folder to sync")
        if path and path not in self.cfg["sources"]:
            self.cfg["sources"].append(path)
            self.list.addItem(path)
            save_config(self.cfg)

    def remove_folder(self):
        item = self.list.currentItem()
        if not item:
            return
        self.cfg["sources"].remove(item.text())
        self.list.takeItem(self.list.row(item))
        save_config(self.cfg)

    def choose_destination(self):
        path = QFileDialog.getExistingDirectory(self, "Choose the Google Drive folder")
        if path:
            self.cfg["destination"] = path
            self.dest_label.setText(path)
            save_config(self.cfg)

    def sync_now(self):
        if self.worker and self.worker.isRunning():
            return
        if not self.cfg["sources"]:
            self.status.setText("Add at least one folder first.")
            return
        if not self.cfg["destination"]:
            self.status.setText("Choose the Google Drive folder first.")
            return
        self.sync_btn.setEnabled(False)
        self.bar.setValue(0)
        self.status.setText("Syncing…")
        self.worker = SyncWorker(self.cfg["sources"], self.cfg["destination"])
        self.worker.progress.connect(self.on_progress)
        self.worker.done.connect(self.on_done)
        self.worker.start()

    def on_progress(self, done, total, name):
        self.bar.setMaximum(max(total, 1))
        self.bar.setValue(done)
        self.status.setText(f"Checking {done} of {total}: {name}")

    def on_done(self, result):
        self.sync_btn.setEnabled(True)
        self.bar.setValue(self.bar.maximum())
        msg = f"Done. Copied {result.copied}, unchanged {result.skipped}."
        if result.failed:
            msg += f" Failed {len(result.failed)}: " + "; ".join(result.failed[:3])
        self.status.setText(msg)


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
