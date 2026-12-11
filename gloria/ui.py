import getpass
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import (QEasingCurve, QPoint, QPropertyAnimation, Qt, QThread, QTimer, QVariantAnimation,
                            Signal)
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygon
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
    QGraphicsOpacityEffect, QPlainTextEdit, QPushButton, QStyle, QSystemTrayIcon, QTableWidget, QToolButton,
    QTableWidgetItem, QVBoxLayout, QWidget, QProgressBar, QStackedWidget, QScrollArea, QSizePolicy,
)

from .engine import candidates, check_writable, human_bytes, validate, run

STATUS_TEXT = {"copied": "Copied", "present": "Already present", "error": "Error"}
STATUS_COLOR = {"copied": "#0e766c", "present": "#64748b", "error": "#dc2626"}
PROGRESS = re.compile(
    r"Local copy (\d+)/(\d+) bytes \((\d+)%\) · (\d+)/(\d+) files · ([^·]+) of ([^·]+) · ([^·]+)/s"
    r"(?: · ([^·]+) left)? · (.*)$"
)


def pulse(widget, owner):
    """Short press animation: the button dips and comes back."""
    effect = widget.graphicsEffect()
    if not isinstance(effect, QGraphicsOpacityEffect):
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
    key = id(widget)
    previous = owner._button_animations.get(key)
    if previous:
        previous.stop()
    animation = QPropertyAnimation(effect, b"opacity", owner)
    animation.setDuration(280)
    animation.setStartValue(1.0)
    animation.setKeyValueAt(0.3, 0.45)
    animation.setEndValue(1.0)
    animation.setEasingCurve(QEasingCurve.OutCubic)
    animation.start()
    owner._button_animations[key] = animation
    animation.finished.connect(lambda: owner._button_animations.pop(key, None))
import sqlite3

from .platform import (INTERVALS, MAC, MEMBERS, WINDOWS, destination_for, detect_member_folder, member_suffix, open_path,
                       schedule, shared_drives, target_for_member)


def button(label, action, layout):
    widget = QPushButton(label)
    widget.clicked.connect(lambda checked=False: action())
    layout.addWidget(widget)
    return widget


def show_text(parent, title, message):
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    layout = QVBoxLayout(dialog)
    content = QPlainTextEdit(message)
    content.setReadOnly(True)
    layout.addWidget(content)
    button("Close", dialog.accept, layout)
    dialog.resize(740, 460)
    dialog.exec()


class Worker(QThread):
    progress = Signal(str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, parent, action):
        super().__init__(parent)
        self.action = action

    def run(self):
        try:
            self.done.emit(self.action(self.progress.emit))
        except Exception as error:
            self.failed.emit(str(error))


class ConnectionDialog(QDialog):
    def __init__(self, parent, existing):
        super().__init__(parent)
        self.setWindowTitle("Edit Connection" if existing else "Add Folder")
        self.resize(700, 340)
        self.store = parent.store
        self.existing = existing
        self.layout = QFormLayout(self)
        self.member = QComboBox()
        self.member.addItems(MEMBERS)
        self.member.setCurrentText(existing["member"] if existing else self.store.setting("member", "Member1"))
        self.member.setEnabled(True)
        self.layout.addRow("Assigned member", self.member)
        member_hint = QLabel("Choose which Gloria member folder this connection will use.")
        member_hint.setStyleSheet("color:#64748b; font-size:11px;")
        self.layout.addRow(member_hint)
        self.source = self.folder_row("FROM · Source folder", "source")
        source_hint = QLabel("Pick the work folder on this computer, for example Desktop or Documents\\Projects.")
        source_hint.setStyleSheet("color:#64748b; font-size:11px;")
        self.layout.addRow(source_hint)
        self.target = self.folder_row("TO · Destination folder", "target")
        self.target_hint = QLabel()
        self.target_hint.setWordWrap(True)
        self.target_hint.setStyleSheet("color:#64748b; font-size:11px;")
        self.layout.addRow(self.target_hint)
        self.auto_target = None
        if not existing:
            self.fill_target(self.member.currentText())
        self._previous_member = self.member.currentText()
        self.member.currentTextChanged.connect(self.member_changed)
        self.smart = QCheckBox("Enable Smart File Organization")
        self.smart.setChecked(bool(existing["smart"]) if existing else True)
        self.layout.addRow(self.smart)
        advanced_toggle = QToolButton()
        advanced_toggle.setText("Advanced settings  ▸")
        advanced_toggle.setCheckable(True)
        advanced_toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        advanced_toggle.setArrowType(Qt.RightArrow)
        self.layout.addRow(advanced_toggle)
        self.advanced_panel = QWidget()
        advanced_form = QFormLayout(self.advanced_panel)
        advanced_form.setContentsMargins(12, 4, 4, 4)
        self.date = QComboBox()
        for label, key in (("Modification date", "modification"), ("Creation date", "creation"),
                           ("Original capture date when available", "capture")):
            self.date.addItem(label, key)
        if existing:
            self.date.setCurrentIndex(self.date.findData(existing["date_mode"]))
        advanced_form.addRow("Organization date", self.date)
        self.smart.toggled.connect(self.date.setEnabled)
        self.date.setEnabled(self.smart.isChecked())
        self.exclusions = QPlainTextEdit()
        self.exclusions.setPlaceholderText("Optional folder names or patterns, one per line")
        self.exclusions.setMaximumHeight(75)
        if existing:
            self.exclusions.setPlainText("\n".join(json.loads(existing["exclusions"])))
        advanced_form.addRow("Additional exclusions", self.exclusions)
        self.advanced_panel.setVisible(False)
        self.layout.addRow(self.advanced_panel)
        advanced_toggle.toggled.connect(
            lambda opened: (self.advanced_panel.setVisible(opened),
                            advanced_toggle.setArrowType(Qt.DownArrow if opened else Qt.RightArrow),
                            advanced_toggle.setText("Advanced settings  ▾" if opened else "Advanced settings  ▸"))
        )
        self.hint = QLabel("Preview the eligible files before starting this connection.")
        self.hint.setWordWrap(True)
        self.layout.addRow(self.hint)
        self.preview_button = button("Preview && Save", self.preview, self.layout)
        self.worker = None

    def folder_row(self, title, field):
        row = QHBoxLayout()
        edit = QLineEdit(self.existing[field] if self.existing else "")
        row.addWidget(edit)
        button("Browse…", lambda: self.browse(edit, field), row)
        self.layout.addRow(title, row)
        return edit

    def fill_target(self, member):
        """Find Gloria_Brain on the Drive for desktop mount and select the chosen member's folder."""
        try:
            found = detect_member_folder(member)
        except OSError:
            found = None
        current = self.target.text().strip()
        if found and (not current or current == self.auto_target):
            self.target.setText(str(found))
            self.auto_target = str(found)
            self.target_hint.setText(f"✓ Found automatically on Google Drive: {found}")
            self.target_hint.setStyleSheet("color:#0e766c; font-size:11px; font-weight:600;")
            return True
        if not found and not current:
            self.target_hint.setText(f"Could not find Gloria_Brain → {member}. Open Google Drive for desktop, " +
                                     ("sign in, then click Browse… and pick it under Google Drive in Finder." if MAC else
                                      "sign in, then click Browse… and pick the folder from This PC."))
            self.target_hint.setStyleSheet("color:#b45309; font-size:11px;")
        return False

    def member_changed(self, new_member):
        old_member = self._previous_member
        current = self.target.text().strip()
        if (not current or current == self.auto_target) and self.fill_target(new_member):
            self._previous_member = new_member
            return
        if current and old_member != new_member:
            try:
                self.target.setText(target_for_member(current, old_member, new_member))
            except ValueError:
                pass
        self._previous_member = new_member

    def browse(self, edit, field):
        start = Path(edit.text()) if edit.text() else Path.home()
        if field == "target" and not edit.text():
            roots = shared_drives()
            member = self.member.currentText()
            start = next((root / member for root in roots if (root / member).is_dir()),
                         roots[0] if roots else start)
        folder = QFileDialog.getExistingDirectory(self, "Select folder", str(start))
        if folder:
            edit.setText(str(Path(folder)))

    def open_folder(self, field):
        try:
            path = Path(self.source.text() if field == "source" else self.target.text())
            if not path.is_dir():
                raise OSError(f"Folder is unavailable: {path}")
            open_path(path)
        except (OSError, AttributeError) as error:
            self.hint.setText(str(error))

    def preview(self):
        if not self.source.text().strip() or not self.target.text().strip():
            self.hint.setText("Select both folders.")
            return
        source = Path(self.source.text().strip())
        target = Path(self.target.text().strip())
        member = self.member.currentText()
        smart = self.smart.isChecked()
        date_mode = self.date.currentData()
        exclusions = self.exclusions.toPlainText().splitlines()
        exclusions = [value.strip().replace("\\", "/") for value in exclusions if value.strip()]
        key = self.existing["id"] if self.existing else None
        if not source.is_absolute() or not target.is_absolute():
            self.hint.setText("Select absolute folder paths.")
            return

        def scan(progress):
            member_suffix(target, member)
            resolved_target = destination_for(target, member)
            validate(source, resolved_target, [row for row in self.store.connections() if row["id"] != key])
            check_writable(resolved_target)
            stats = {"eligible": 0, "excluded_files": 0, "excluded_folders": 0}
            paths = []
            for path in candidates(source, exclusions, stats):
                if len(paths) < 500:
                    paths.append(str(path.relative_to(source)))
            return resolved_target, stats, paths

        def save(result):
            resolved_target, stats, paths = result
            count = stats["eligible"]
            preview = (f"FROM: {source}\nTO: {resolved_target}\n\n"
                       f"{count:,} eligible files · {stats['excluded_files']:,} files filtered · "
                       f"{stats['excluded_folders']:,} folders filtered. Showing up to 500.\n\n" +
                       ("No eligible files found. Confirm FROM is the folder that contains the work files. "
                        "Hidden/system files, temporary files and excluded folders are skipped."
                        if count == 0 else "\n".join(paths)))
            show_text(self, "Sync preview", preview)
            if QMessageBox.question(self, "Save connection?", "Save these folders and filters?") != QMessageBox.Yes:
                return
            values = (str(source), str(resolved_target), member, int(smart), date_mode, json.dumps(exclusions))
            with self.store.open() as db:
                if key is None:
                    db.execute(
                        "INSERT INTO connections(source,target,member,smart,date_mode,exclusions,previewed) "
                        "VALUES (?,?,?,?,?,?,1)", values,
                    )
                else:
                    db.execute(
                        "UPDATE connections SET source=?,target=?,member=?,smart=?,date_mode=?,"
                        "exclusions=?,previewed=1,enabled=0 WHERE id=?", (*values, key),
                    )
                    db.execute("DELETE FROM files WHERE connection_id=?", (key,))
            self.store.set("member", member)
            self.accept()

        self.preview_button.setEnabled(False)
        self.hint.setText("Scanning eligible files and checking the destination…")
        self.worker = Worker(self, scan)
        self.worker.done.connect(save, Qt.QueuedConnection)
        self.worker.failed.connect(self.hint.setText)
        self.worker.finished.connect(lambda: self.preview_button.setEnabled(True))
        self.worker.start()

    def reject(self):
        if self.worker is None or not self.worker.isRunning():
            super().reject()


class FeedRow(QFrame):
    def __init__(self, when, name, size, status, detail):
        super().__init__()
        self.setObjectName("feedRow")
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 6, 10, 6)
        dot = QLabel("●")
        dot.setStyleSheet(f"color:{STATUS_COLOR.get(status, '#64748b')}; background:transparent;")
        row.addWidget(dot)
        label = QLabel(f"<b>{name}</b>" + (f"  <span style='color:#64748b'>{detail}</span>" if detail else ""))
        label.setTextFormat(Qt.RichText)
        label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        row.addWidget(label, 1)
        meta = QLabel(f"{human_bytes(size or 0)} · {STATUS_TEXT.get(status, status)} · {when[11:19]}")
        meta.setStyleSheet("color:#64748b; background:transparent;")
        row.addWidget(meta)


class MainWindow(QMainWindow):
    def __init__(self, store):
        super().__init__()
        self.store = store
        self.worker = None
        self.rows = []
        self.quitting = False
        self._button_animations = {}
        self._fades = []
        self.last_event = None
        self.setWindowTitle("Gloria Sync Manager")
        self.resize(1120, 760)
        self.setMinimumSize(820, 560)
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(24, 18, 24, 18)
        header = QHBoxLayout()
        title = QLabel("Gloria Sync Manager")
        title.setObjectName("title")
        header.addWidget(title)
        header.addStretch()
        self.nav_dashboard = self.make_button("Dashboard", lambda: self.show_page(0), header)
        self.nav_history = self.make_button("Sync History", self.history, header)
        self.make_button("Settings", self.settings, header)
        for nav in (self.nav_dashboard, self.nav_history):
            nav.setObjectName("nav")
            nav.setCheckable(True)
        outer.addLayout(header)
        self.pages = QStackedWidget()
        outer.addWidget(self.pages, 1)

        # Dashboard page
        dashboard = QWidget()
        layout = QVBoxLayout(dashboard)
        layout.setContentsMargins(0, 8, 0, 0)
        cards = QHBoxLayout()
        self.cards = []
        for caption in ("Employee", "Drive for desktop", "Latest successful local copy"):
            card = QFrame()
            card.setObjectName("card")
            box = QVBoxLayout(card)
            box.addWidget(QLabel(caption))
            value = QLabel()
            value.setObjectName("value")
            value.setWordWrap(True)
            box.addWidget(value)
            cards.addWidget(card, 1)
            self.cards.append(value)
        layout.addLayout(cards)
        self.cloud = QLabel("Cloud upload · Unverified. Check Drive for desktop for upload activity.")
        self.cloud.setObjectName("muted")
        layout.addWidget(self.cloud)
        self.sync_state = QLabel("Sync status · No connections yet")
        self.sync_state.setObjectName("syncState")
        self.sync_state.setWordWrap(True)
        layout.addWidget(self.sync_state)

        self.progress_panel = QFrame()
        self.progress_panel.setObjectName("card")
        panel = QVBoxLayout(self.progress_panel)
        activity_row = QHBoxLayout()
        self.activity_arrow = QLabel()
        self.activity_arrow.setFixedSize(28, 28)
        self.activity_arrow.setVisible(False)
        self.activity_angle = 0
        self.activity_timer = QTimer(self)
        self.activity_timer.timeout.connect(self.rotate_activity_arrow)
        self.activity = QProgressBar()
        self.activity.setRange(0, 100)
        self.activity.setValue(0)
        self.activity.setFormat("%p%")
        self.activity.setToolTip("Local copy progress by bytes. Google Drive cloud upload is tracked by Drive for desktop.")
        self.activity.setVisible(False)
        activity_row.addWidget(self.activity_arrow)
        activity_row.addWidget(self.activity, 1)
        panel.addLayout(activity_row)
        stats = QHBoxLayout()
        self.stat_files = QLabel("Files · –")
        self.stat_bytes = QLabel("Data · –")
        self.stat_percent = QLabel("Done · –")
        self.stat_speed = QLabel("Speed · –")
        for widget in (self.stat_files, self.stat_bytes, self.stat_percent, self.stat_speed):
            widget.setObjectName("stat")
            stats.addWidget(widget, 1)
        panel.addLayout(stats)
        self.current_file = QLabel("Waiting for the next sync.")
        self.current_file.setObjectName("muted")
        self.current_file.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        panel.addWidget(self.current_file)
        layout.addWidget(self.progress_panel)

        actions = QHBoxLayout()
        self.make_button("+ Add Folder", lambda: self.edit(None), actions).setObjectName("primary")
        self.start_button = self.make_button("Start Sync", lambda: self.enable(True), actions)
        self.start_button.setToolTip("Start automatic background sync and copy now.")
        self.pause_button = self.make_button("Pause", lambda: self.enable(False), actions)
        self.pause_button.setToolTip("Pause background sync and stop after the current file.")
        self.make_button("Sync Now", self.sync_now, actions)
        actions.addStretch()
        layout.addLayout(actions)

        middle = QHBoxLayout()
        left = QVBoxLayout()
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Source folder", "Destination folder", "Mode", "Status"])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().hide()
        for column in (0, 1):
            self.table.horizontalHeader().setSectionResizeMode(column, QHeaderView.Stretch)
        left.addWidget(self.table, 1)
        management = QHBoxLayout()
        self.make_button("Edit", lambda: self.for_selection(self.edit), management)
        self.make_button("Remove", lambda: self.for_selection(self.remove), management)
        self.make_button("Open Source", lambda: self.for_selection(self.open_source), management)
        self.make_button("Open Destination", lambda: self.for_selection(self.open_target), management)
        self.make_button("View History", self.history, management)
        management.addStretch()
        left.addLayout(management)
        middle.addLayout(left, 3)
        feed_box = QFrame()
        feed_box.setObjectName("card")
        feed_layout = QVBoxLayout(feed_box)
        feed_title = QLabel("Live activity")
        feed_title.setObjectName("section")
        feed_layout.addWidget(feed_title)
        self.feed_area = QScrollArea()
        self.feed_area.setWidgetResizable(True)
        self.feed_area.setFrameShape(QFrame.NoFrame)
        feed_inner = QWidget()
        self.feed = QVBoxLayout(feed_inner)
        self.feed.setContentsMargins(0, 0, 0, 0)
        self.feed.setSpacing(4)
        self.feed_empty = QLabel("Copied files will appear here as they sync.")
        self.feed_empty.setObjectName("muted")
        self.feed.addWidget(self.feed_empty)
        self.feed.addStretch()
        self.feed_area.setWidget(feed_inner)
        feed_layout.addWidget(self.feed_area, 1)
        middle.addWidget(feed_box, 2)
        layout.addLayout(middle, 1)
        self.status = QLabel("Ready")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.pages.addWidget(dashboard)
        self.pages.addWidget(self.build_history_page())
        self.nav_dashboard.setChecked(True)

        self.icon = self.style().standardIcon(QStyle.SP_DirIcon)
        self.setWindowIcon(self.icon)
        self.tray = QSystemTrayIcon(self.icon, self)
        menu = QMenu(self)
        menu.addAction("Open Gloria", self.show_window)
        menu.addAction("Sync Now", self.sync_now)
        menu.addAction("Quit Gloria window", self.quit_window)
        self.tray.setContextMenu(menu)
        self.tray.setToolTip("Gloria Sync Manager")
        self.tray.activated.connect(self.tray_activated)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(10000)
        self.theme()
        self.load_feed(initial=True)
        self.refresh()
        if any(row["enabled"] for row in self.rows):
            self.reconcile()

    def make_button(self, label, action, layout):
        widget = QPushButton(label)
        widget.setCursor(Qt.PointingHandCursor)
        widget.clicked.connect(lambda checked=False: (pulse(widget, self), action()))
        layout.addWidget(widget)
        return widget

    def build_history_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        top = QHBoxLayout()
        self.make_button("← Back", lambda: self.show_page(0), top)
        heading = QLabel("Sync History")
        heading.setObjectName("section")
        top.addWidget(heading)
        top.addStretch()
        self.make_button("Refresh", self.load_history, top)
        layout.addLayout(top)
        totals = QHBoxLayout()
        self.history_cards = {}
        for key, caption in (("copied", "Files copied"), ("bytes", "Data copied"),
                             ("errors", "Errors"), ("last", "Last successful copy")):
            card = QFrame()
            card.setObjectName("card")
            box = QVBoxLayout(card)
            box.addWidget(QLabel(caption))
            value = QLabel("–")
            value.setObjectName("big")
            box.addWidget(value)
            totals.addWidget(card, 1)
            self.history_cards[key] = value
        layout.addLayout(totals)
        filters = QHBoxLayout()
        self.history_filter = QComboBox()
        for label, key in (("All files", ""), ("Copied", "copied"), ("Already present", "present"), ("Errors", "error")):
            self.history_filter.addItem(label, key)
        self.history_filter.currentIndexChanged.connect(self.load_history)
        self.history_search = QLineEdit()
        self.history_search.setPlaceholderText("Search file name or folder…")
        self.history_search.textChanged.connect(self.load_history)
        filters.addWidget(self.history_filter)
        filters.addWidget(self.history_search, 1)
        layout.addLayout(filters)
        self.history_files = QTableWidget(0, 5)
        self.history_files.setHorizontalHeaderLabels(["Time", "File", "Size", "Destination", "Status"])
        self.history_files.setEditTriggers(QTableWidget.NoEditTriggers)
        self.history_files.setSelectionBehavior(QTableWidget.SelectRows)
        self.history_files.verticalHeader().hide()
        self.history_files.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.history_files.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.history_files.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        layout.addWidget(self.history_files, 3)
        runs_title = QLabel("Runs")
        runs_title.setObjectName("section")
        layout.addWidget(runs_title)
        self.history_runs = QTableWidget(0, 6)
        self.history_runs.setHorizontalHeaderLabels(["Started", "Folder", "Copied", "Already present", "Errors", "Result"])
        self.history_runs.setEditTriggers(QTableWidget.NoEditTriggers)
        self.history_runs.verticalHeader().hide()
        self.history_runs.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.history_runs.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.history_runs.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        layout.addWidget(self.history_runs, 2)
        return page

    def show_page(self, index):
        self.nav_dashboard.setChecked(index == 0)
        self.nav_history.setChecked(index == 1)
        if self.pages.currentIndex() == index:
            return
        self.pages.setCurrentIndex(index)
        page = self.pages.currentWidget()
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        self.fade(effect, 220, lambda: page.setGraphicsEffect(None))

    def fade(self, effect, duration, finished=None):
        animation = QPropertyAnimation(effect, b"opacity", self)
        animation.setDuration(duration)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.OutCubic)
        self._fades.append(animation)

        def done():
            if animation in self._fades:
                self._fades.remove(animation)
            if finished:
                finished()
        animation.finished.connect(done)
        animation.start()

    def count_up(self, label, value, render):
        label.setText(render(0))
        animation = QVariantAnimation(self)
        animation.setDuration(650)
        animation.setStartValue(0)
        animation.setEndValue(int(value))
        animation.setEasingCurve(QEasingCurve.OutCubic)
        animation.valueChanged.connect(lambda current: label.setText(render(int(current))))
        self._fades.append(animation)
        animation.finished.connect(lambda: self._fades.remove(animation) if animation in self._fades else None)
        animation.start()

    def load_feed(self, initial=False):
        with self.store.open() as db:
            if self.last_event is None:
                rows = db.execute("SELECT * FROM events ORDER BY id DESC LIMIT 12").fetchall()[::-1]
            else:
                rows = db.execute("SELECT * FROM events WHERE id>? ORDER BY id LIMIT 50",
                                  (self.last_event,)).fetchall()
        for row in rows[-12:]:
            self.feed_empty.setVisible(False)
            item = FeedRow(row["at"], Path(row["source"]).name, row["size"], row["status"], row["detail"])
            self.feed.insertWidget(0, item)
            if not initial:
                effect = QGraphicsOpacityEffect(item)
                item.setGraphicsEffect(effect)
                self.fade(effect, 450, lambda item=item: item.setGraphicsEffect(None))
        if rows:
            self.last_event = rows[-1]["id"]
        elif self.last_event is None:
            self.last_event = 0
        while self.feed.count() > 14:  # 12 rows + empty label + stretch
            widget = self.feed.itemAt(self.feed.count() - 3).widget()
            if widget is None or widget is self.feed_empty:
                break
            self.feed.removeWidget(widget)
            widget.deleteLater()

    def history(self):
        self.load_history()
        self.show_page(1)

    def load_history(self, *_):
        status = self.history_filter.currentData()
        text = f"%{self.history_search.text().strip()}%"
        with self.store.open() as db:
            files = db.execute(
                "SELECT * FROM events WHERE (?='' OR status=?) AND (source LIKE ? OR IFNULL(target,'') LIKE ?) "
                "ORDER BY id DESC LIMIT 1000", (status, status, text, text)).fetchall()
            runs = db.execute("SELECT runs.*, connections.source FROM runs LEFT JOIN connections "
                              "ON runs.connection_id=connections.id ORDER BY runs.id DESC LIMIT 200").fetchall()
            totals = db.execute(
                "SELECT IFNULL(SUM(status='copied'),0) AS copied, IFNULL(SUM(CASE WHEN status='copied' THEN size END),0) "
                "AS bytes, IFNULL(SUM(status='error'),0) AS errors FROM events").fetchone()
            success = db.execute("SELECT finished FROM runs WHERE finished IS NOT NULL AND errors=0 "
                                 "ORDER BY id DESC LIMIT 1").fetchone()
        self.count_up(self.history_cards["copied"], totals["copied"], lambda value: f"{value:,}")
        self.count_up(self.history_cards["bytes"], totals["bytes"], human_bytes)
        self.count_up(self.history_cards["errors"], totals["errors"], lambda value: f"{value:,}")
        self.history_cards["last"].setText(success["finished"].replace("T", " ")[:19] if success else "Not yet")
        self.history_files.setRowCount(len(files))
        for index, row in enumerate(files):
            values = (row["at"].replace("T", " ")[:19], Path(row["source"]).name, human_bytes(row["size"] or 0),
                      row["target"] or row["detail"] or "", STATUS_TEXT.get(row["status"], row["status"]))
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(row["source"] if column == 1 else value)
                if column == 4:
                    item.setForeground(QColor(STATUS_COLOR.get(row["status"], "#64748b")))
                self.history_files.setItem(index, column, item)
        self.history_runs.setRowCount(len(runs))
        for index, row in enumerate(runs):
            result = row["detail"] or ("Finished" if row["finished"] else "In progress")
            match = PROGRESS.search(result)
            if match:
                result = f"{match.group(4)}/{match.group(5)} files · {match.group(6).strip()} of {match.group(7).strip()}"
            values = ((row["started"] or "").replace("T", " ")[:19], row["source"] or "Removed connection",
                      str(row["copied"]), str(row["skipped"]), str(row["errors"]), result)
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.history_runs.setItem(index, column, item)

    def show_progress(self, detail):
        match = PROGRESS.search(detail or "")
        if not match:
            self.current_file.setText(detail or "")
            return
        done, total, percent, index, count, done_text, total_text, speed, left, name = match.groups()
        self.activity.setValue(int(percent))
        self.activity.setFormat(f"{percent}%  ·  {done_text.strip()} of {total_text.strip()}  ·  {index}/{count} files")
        self.stat_files.setText(f"Files · {index} / {count}")
        self.stat_bytes.setText(f"Data · {done_text.strip()} / {total_text.strip()}")
        self.stat_percent.setText(f"Done · {percent}%" + (f" · {left.strip()} left" if left else ""))
        self.stat_speed.setText(f"Speed · {speed.strip()}/s")
        self.current_file.setText(f"Now copying: {name}")

    def theme(self):
        dark = self.store.setting("dark", "0") == "1"
        background, surface, ink, border = (
            ("#111827", "#1f2937", "#e5edf7", "#394861") if dark
            else ("#f2f6fa", "#ffffff", "#172b40", "#d7e2ed")
        )
        QApplication.instance().setStyle("Fusion")
        QApplication.instance().setStyleSheet(f"""
            QWidget {{ background:{background}; color:{ink}; font-size:13px; }}
            QLabel#title {{ font-size:26px; font-weight:700; }}
            QLabel#value {{ font-size:15px; font-weight:600; }}
            QLabel#syncState {{ font-weight:600; padding:8px 10px; border:1px solid {border}; border-radius:7px; background:{surface}; }}
            QFrame#card, QFrame#card QLabel {{ background:{surface}; }}
            QFrame#card {{ border:1px solid {border}; border-radius:12px; }}
            QProgressBar {{ border:1px solid {border}; border-radius:7px; background:{surface};
                color:{ink}; text-align:center; min-height:20px; padding:1px; }}
            QProgressBar::chunk {{ background:#4285f4; border-radius:5px; }}
            QPushButton, QLineEdit, QComboBox, QPlainTextEdit, QTableWidget {{
                background:{surface}; border:1px solid {border}; border-radius:7px; padding:7px;
            }}
            QPushButton:hover, QToolButton:hover {{ border-color:#4285f4; }}
            QPushButton:pressed {{ background:#dbeafe; }}
            QPushButton#primary {{ color:white; background:#0e766c; font-weight:600; }}
            QHeaderView::section {{ color:{ink}; background:{background}; padding:8px; border:0; }}
            QTableWidget::item:selected {{ color:white; background:#0e766c; }}
            QLabel#section {{ font-size:16px; font-weight:700; }}
            QLabel#big {{ font-size:24px; font-weight:700; }}
            QLabel#muted {{ color:#64748b; }}
            QLabel#stat {{ font-weight:600; padding:4px 0; }}
            QFrame#card QLabel#stat, QFrame#card QLabel#big, QFrame#card QLabel#section,
            QFrame#card QLabel#muted, QFrame#card QScrollArea, QFrame#card QScrollArea > QWidget > QWidget {{ background:{surface}; }}
            QFrame#feedRow {{ background:{background}; border-radius:8px; }}
            QFrame#feedRow QLabel {{ background:transparent; }}
            QPushButton#nav {{ border:0; padding:8px 14px; }}
            QPushButton#nav:checked {{ color:white; background:#0e766c; font-weight:600; }}
        """)

    def selection(self):
        index = self.table.currentRow()
        return self.rows[index] if 0 <= index < len(self.rows) else None

    def for_selection(self, action):
        selected = self.selection()
        if selected is None:
            self.status.setText("Select a folder connection first.")
        else:
            action(selected)

    def refresh(self):
        try:
            self._refresh()
        except sqlite3.Error as error:
            self.status.setText(f"Could not read Gloria settings: {error}")

    def _refresh(self):
        selected = self.selection()
        self.rows = self.store.connections()
        self.table.setRowCount(len(self.rows))
        for index, row in enumerate(self.rows):
            for column, text in enumerate((row["source"], row["target"],
                                          "Smart organizer" if row["smart"] else "Standard",
                                          "Active" if row["enabled"] else "Paused")):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                if column == 0:
                    item.setIcon(self.icon)
                self.table.setItem(index, column, item)
            if selected and selected["id"] == row["id"]:
                self.table.selectRow(index)
        if self.rows and not selected:
            self.table.selectRow(0)
        roots = shared_drives()
        drives = ", ".join(sorted({root.drive for root in roots}))
        self.cards[1].setText(f"Gloria_Brain found · {drives}" if roots else "Gloria_Brain mount not detected")
        members = ", ".join(sorted({row["member"] for row in self.rows})) or self.store.setting("member", "Member1")
        active = sum(row["enabled"] for row in self.rows)
        self.cards[0].setText(f"{self.store.setting('employee', getpass.getuser())}\n{members} · {active} active")
        with self.store.open() as db:
            last = db.execute("SELECT * FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
            running = db.execute(
                "SELECT * FROM runs WHERE finished IS NULL ORDER BY id DESC LIMIT 1"
            ).fetchone()
            success = db.execute(
                "SELECT finished FROM runs WHERE finished IS NOT NULL AND errors=0 "
                "AND detail!='Connection paused, removed, or changed.' ORDER BY id DESC LIMIT 1"
            ).fetchone()
        totals = (f"{last['copied']} copied · {last['skipped']} already present (SHA-256 match) · "
                  f"{last['errors']} errors"
                  if last else "No runs yet")
        if running:
            totals = (f"In progress · {running['copied']} copied · "
                      f"{running['skipped']} already present · "
                      f"{running['errors']} errors")
        schedule_at = self.store.setting("schedule_at", "")
        next_run = "Scheduling inactive"
        if active and schedule_at:
            interval = int(self.store.setting("interval", "5"))
            anchor = datetime.fromisoformat(schedule_at)
            now = datetime.now().astimezone()
            steps = max(0, int((now - anchor).total_seconds() // (interval * 60)) + 1)
            expected = anchor + timedelta(minutes=steps * interval)
            next_run = f"Next scheduled run (estimated) {expected:%H:%M}"
        self.cards[2].setText(f"{success['finished'].replace('T', ' ') if success else 'No completed copy yet'}\n"
                              f"{totals}\n{next_run}")
        self.load_feed()
        busy = bool(running) or bool(self.worker and self.worker.isRunning())
        wanted = 1000 if busy else 10000
        if self.timer.interval() != wanted:
            self.timer.start(wanted)
        if running:
            match = re.search(r"Local copy (\d+)/(\d+) bytes \((\d+)%\)", running["detail"] or "")
            self.activity.setVisible(True)
            self.activity_arrow.setVisible(True)
            if not self.activity_timer.isActive():
                self.activity_timer.start(70)
            self.activity.setValue(int(match.group(3)) if match else 0)
            self.show_progress(running["detail"])
            self.sync_state.setText(
                f"Sync status · COPYING — {running['copied']} copied, "
                f"{running['skipped']} already present (SHA-256 match), {running['errors']} errors."
            )
        else:
            self.activity.setVisible(False)
            self.activity_arrow.setVisible(False)
            self.activity_timer.stop()
        if not running and not self.rows:
            self.sync_state.setText("Sync status · Add a folder connection to begin.")
        elif not running and not active:
            self.sync_state.setText("Sync status · PAUSED — all connections are paused.")
        elif not running and last and last["errors"]:
            self.sync_state.setText(f"Sync status · NEEDS ATTENTION — {last['detail'] or 'See Sync History.'}")
        elif not running:
            self.sync_state.setText(f"Sync status · READY — {active} connection(s) active. {next_run}.")

    def edit(self, row):
        if self.worker and self.worker.isRunning():
            self.status.setText("Wait for the current copy to finish before editing folders.")
            return
        if ConnectionDialog(self, row).exec():
            self.reconcile()
            self.refresh()

    def reconcile(self):
        try:
            if not getattr(sys, "frozen", False):
                if WINDOWS or MAC:
                    self.status.setText("Install the packaged app to enable background scheduling.")
                return False
            interval = int(self.store.setting("interval", "5")) if any(
                row["enabled"] for row in self.store.connections()
            ) else None
            anchor = schedule(Path(sys.executable), interval)
            self.store.set("schedule_at", anchor or "")
            self.status.setText("Background scheduling updated.")
            return True
        except (OSError, ValueError, RuntimeError) as error:
            self.store.set("schedule_at", "")
            self.status.setText(f"Could not update Windows scheduling. {error}")
            return False

    def enable(self, enabled):
        connections = self.store.connections()
        if not connections:
            self.status.setText("First click Add Folder, choose your member and select FROM and TO folders.")
            return
        failures = []
        with self.store.open() as db:
            for row in connections:
                if enabled:
                    try:
                        check_writable(destination_for(row["target"], row["member"]))
                    except (OSError, ValueError) as error:
                        failures.append(f"{row['source']}: {error}")
                        db.execute("UPDATE connections SET enabled=0 WHERE id=?", (row["id"],))
                        continue
                db.execute("UPDATE connections SET enabled=? WHERE id=?", (int(enabled), row["id"]))
        self.reconcile()
        self.refresh()
        if failures:
            self.status.setText("Some connections could not start. " + " | ".join(failures))
            if any(row["enabled"] for row in self.store.connections()):
                self.sync_now()
        elif enabled:
            self.sync_now()
        else:
            self.status.setText("Paused. Background schedule is off; the current file will finish first.")

    def remove(self, row):
        if QMessageBox.question(self, "Remove connection?", "Keep the source and all copied files?") != QMessageBox.Yes:
            return
        with self.store.open() as db:
            db.execute("DELETE FROM connections WHERE id=?", (row["id"],))
        self.reconcile()
        self.refresh()

    def open_source(self, row):
        try:
            source = Path(row["source"])
            if not source.is_dir():
                raise OSError(f"Source folder is unavailable: {source}")
            open_path(source)
        except (OSError, AttributeError) as error:
            self.status.setText(str(error))

    def open_target(self, row):
        try:
            open_path(destination_for(row["target"], row["member"]))
        except (OSError, ValueError, AttributeError) as error:
            self.status.setText(str(error))

    def sync_now(self):
        if self.worker and self.worker.isRunning():
            self.status.setText("Sync is already running. Follow the blue progress bar above.")
            return
        if not any(row["enabled"] for row in self.store.connections()):
            self.status.setText("No active folders. Click Start Sync to begin, or Add Folder first.")
            return
        self.status.setText("Starting local copy…")
        self.activity.setVisible(True)
        self.activity_arrow.setVisible(True)
        if not self.activity_timer.isActive():
            self.activity_timer.start(70)
        self.activity.setValue(0)
        self.timer.start(1000)
        self.worker = Worker(self, lambda progress: run(self.store, progress))
        self.worker.progress.connect(self.update_activity)
        self.worker.done.connect(self.sync_finished)
        self.worker.failed.connect(self.status.setText)
        self.worker.start()

    def sync_finished(self, ran):
        if ran:
            with self.store.open() as db:
                result = db.execute("SELECT copied, skipped, errors FROM runs "
                                    "WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
            self.status.setText(
                f"Local copy finished: {result['copied']} copied · {result['skipped']} already present · "
                f"{result['errors']} errors. Cloud upload is shown by Drive for desktop."
            )
        else:
            self.status.setText("Another copy job is already running. Its progress is shown above.")
        self.refresh()

    def update_activity(self, message):
        if message.startswith("COPYING|"):
            _, percent, detail = message.split("|", 2)
            self.activity.setVisible(True)
            self.activity_arrow.setVisible(True)
            if not self.activity_timer.isActive():
                self.activity_timer.start(70)
            self.activity.setValue(int(percent))
            self.show_progress(detail)
            self.status.setText("Copying…  " + self.current_file.text())
        else:
            self.status.setText(message)

    def rotate_activity_arrow(self):
        pixmap = QPixmap(28, 28)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.translate(14, 14)
        painter.rotate(self.activity_angle)
        color = QColor("#0e766c")
        painter.setPen(QPen(color, 2.2, Qt.SolidLine, Qt.RoundCap))
        painter.setBrush(Qt.NoBrush)
        painter.drawArc(-9, -9, 18, 18, 35 * 16, 285 * 16)
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawPolygon(QPolygon([QPoint(7, -8), QPoint(12, -8), QPoint(10, -3)]))
        painter.end()
        self.activity_arrow.setPixmap(pixmap)
        self.activity_angle = (self.activity_angle + 18) % 360

    def settings(self):
        if self.worker and self.worker.isRunning():
            self.status.setText("Wait for the current copy to finish before changing the assigned member.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Profile & Settings")
        form = QFormLayout(dialog)
        employee = QLineEdit(self.store.setting("employee", getpass.getuser()))
        interval = QComboBox()
        for value in INTERVALS:
            interval.addItem(f"{value} min", value)
        interval.setCurrentIndex(interval.findData(int(self.store.setting("interval", "5"))))
        dark = QCheckBox("Use dark mode")
        dark.setChecked(self.store.setting("dark", "0") == "1")
        form.addRow("Employee name", employee)
        form.addRow("Copy interval", interval)
        form.addRow(dark)
        button("Save", dialog.accept, form)
        if dialog.exec():
            self.store.set("employee", employee.text().strip() or getpass.getuser())
            self.store.set("interval", interval.currentData())
            self.store.set("dark", int(dark.isChecked()))
            self.theme()
            self.reconcile()
            self.refresh()

    def tray_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.show_window()

    def show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_window(self):
        self.quitting = True
        self.close()
        self.quitting = False

    def closeEvent(self, event):
        if self.tray.isVisible() and not self.quitting:
            event.ignore()
            self.hide()
        elif self.worker and self.worker.isRunning():
            event.ignore()
            self.status.setText("Wait for the current copy to finish before quitting.")
        else:
            event.accept()
