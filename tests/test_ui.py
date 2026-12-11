import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QComboBox, QMessageBox

from gloria.store import Store
from gloria.ui import ConnectionDialog, MainWindow


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_browse_preview_save_and_dashboard(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "Documents"
            source.mkdir()
            (source / "project.txt").write_text("project", encoding="utf-8")
            drive = root / "Shared drives" / "Gloria_Brain"
            target = drive / "Member1"
            target.mkdir(parents=True)
            store = Store(root / "config")
            with patch("gloria.ui.shared_drives", return_value=[drive]):
                window = MainWindow(store)
                dialog = ConnectionDialog(window, None)
                self.assertTrue(dialog.member.isEnabled())
                with patch("gloria.ui.QFileDialog.getExistingDirectory", side_effect=[str(source), str(target)]) as picker:
                    dialog.browse(dialog.source, "source")
                    dialog.browse(dialog.target, "target")
                    self.assertEqual(picker.call_args.args[2], str(target))
                self.assertTrue(dialog.smart.isChecked())
                with patch("gloria.ui.show_text") as preview, patch(
                    "gloria.ui.QMessageBox.question", return_value=QMessageBox.Yes
                ):
                    dialog.preview()
                    self.assertTrue(dialog.worker.wait(5000))
                    self.app.processEvents()
                    self.assertIn("project.txt", preview.call_args.args[2])
                window.refresh()
                self.assertEqual(window.table.rowCount(), 1)
                self.assertEqual(window.table.item(0, 3).text(), "Paused")
                self.assertIn("Unverified", window.cloud.text())
                window.quit_window()
                window.deleteLater()
                self.app.processEvents()

    def test_dashboard_buttons_control_all_connections(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            drive = root / "Shared drives" / "Gloria_Brain"
            target = drive / "Member1"
            target.mkdir(parents=True)
            source = root / "Documents"
            source.mkdir()
            (source / "test.txt").write_text("copy test", encoding="utf-8")
            store = Store(root / "config")
            with store.open() as db:
                db.execute(
                    "INSERT INTO connections(source,target,member,smart,date_mode,exclusions,previewed) "
                    "VALUES (?,?,?,?,?,?,1)",
                    (str(source), str(target), "Member1", 1, "modification", "[]"),
                )
            window = MainWindow(store)
            self.assertEqual(window.table.currentRow(), 0)
            self.assertEqual(window.start_button.text(), "Start Sync")
            self.assertFalse(hasattr(window, "sync_now_button"))
            self.assertIn("background:#4285f4", QApplication.instance().styleSheet())
            with patch.object(window, "reconcile", return_value=True), patch.object(window, "sync_now") as sync:
                window.start_button.click()
                self.assertEqual(store.connections()[0]["enabled"], 1)
                self.assertEqual(window.table.item(0, 3).text(), "Active")
                sync.assert_called_once()
                self.assertIn(id(window.start_button), window._button_animations)
                window.pause_button.click()
                self.assertEqual(store.connections()[0]["enabled"], 0)
                self.assertEqual(window.table.item(0, 3).text(), "Paused")
                self.assertIn("Paused. Background schedule is off", window.status.text())
                self.assertIn(id(window.pause_button), window._button_animations)
            window.sync_now()
            self.assertIn("No active folders", window.status.text())
            window.quit_window()
            window.deleteLater()
            self.app.processEvents()

    def test_add_folder_member_selector_changes_member_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "Shared drives" / "Gloria_Brain" / "Member1"
            target.mkdir(parents=True)
            (target.parent / "Member2").mkdir()
            source = root / "Documents"
            source.mkdir()
            store = Store(root / "config")
            with store.open() as db:
                db.execute(
                    "INSERT INTO connections(source,target,member,smart,date_mode,exclusions,previewed,enabled) "
                    "VALUES (?,?,?,?,?,?,1,1)",
                    (str(source), str(target), "Member1", 1, "modification", "[]"),
                )
            window = MainWindow(store)
            row = store.connections()[0]
            dialog = ConnectionDialog(window, row)
            self.assertTrue(dialog.member.isEnabled())
            self.assertGreaterEqual(dialog.member.findText("Owner"), 0)
            self.assertEqual(dialog.member.currentText(), "Member1")
            dialog.member.setCurrentText("Member2")
            self.assertEqual(Path(dialog.target.text()), target.parent / "Member2")
            window.quit_window()
            window.deleteLater()
            self.app.processEvents()

    def test_dashboard_restores_activity_and_rotates_arrow(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "Shared drives" / "Gloria_Brain" / "Member1"
            target.mkdir(parents=True)
            source = root / "Documents"
            source.mkdir()
            store = Store(root / "config")
            with store.open() as db:
                connection_id = db.execute(
                    "INSERT INTO connections(source,target,member,smart,date_mode,exclusions,previewed,enabled) "
                    "VALUES (?,?,?,?,?,?,1,1)",
                    (str(source), str(target), "Member1", 1, "modification", "[]"),
                ).lastrowid
                db.execute("INSERT INTO runs(connection_id,started,detail) VALUES (?,?,?)",
                           (connection_id, "2026-12-11T12:00:00+05:30",
                            "Local copy 50/100 bytes (50%) · 1/2 files · file.txt"))
            window = MainWindow(store)
            self.assertFalse(window.activity.isHidden())
            self.assertEqual(window.activity.value(), 50)
            self.assertTrue(window.activity_timer.isActive())
            angle = window.activity_angle
            window.rotate_activity_arrow()
            self.assertNotEqual(window.activity_angle, angle)
            self.assertIn("already present (SHA-256 match)", window.sync_state.text())
            window.quit_window()
            window.deleteLater()
            self.app.processEvents()

    def test_successful_already_present_run_updates_last_success(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = Store(root / "config")
            with store.open() as db:
                connection_id = db.execute(
                    "INSERT INTO connections(source,target,member,smart,date_mode,exclusions,previewed) "
                    "VALUES (?,?,?,?,?,?,1)",
                    (str(root), str(root), "Member1", 1, "modification", "[]"),
                ).lastrowid
                db.execute(
                    "INSERT INTO runs(connection_id,started,finished,copied,skipped,errors,detail) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (connection_id, "old", "2026-12-01T00:00:00+00:00", 1, 0, 0, "copied"),
                )
                db.execute(
                    "INSERT INTO runs(connection_id,started,finished,copied,skipped,errors,detail) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (connection_id, "new", "2026-12-11T12:30:00+05:30", 0, 4, 0, "already present"),
                )
            window = MainWindow(store)
            self.assertIn("2026-12-11 12:30:00+05:30", window.cards[2].text())
            window.quit_window()
            window.deleteLater()
            self.app.processEvents()

    def test_launch_repairs_existing_schedule_registration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "Documents"
            source.mkdir()
            target = root / "Gloria_Brain" / "Member1"
            target.mkdir(parents=True)
            store = Store(root / "config")
            store.set("schedule_at", "2026-12-11T12:00:00+00:00")
            with store.open() as db:
                db.execute(
                    "INSERT INTO connections(source,target,member,smart,date_mode,exclusions,enabled,previewed) "
                    "VALUES (?,?,?,?,?,?,1,1)",
                    (str(source), str(target), "Member1", 1, "modification", "[]"),
                )
            with patch("gloria.ui.WINDOWS", True), patch("gloria.ui.shared_drives", return_value=[]), \
                 patch("gloria.ui.sys.frozen", True, create=True), \
                 patch("gloria.ui.schedule", return_value="2026-12-11T12:05:00+00:00") as schedule:
                window = MainWindow(store)
                schedule.assert_called_once()
                window.quit_window()
                window.deleteLater()
                self.app.processEvents()

    def test_start_sync_button_copies_and_pause_disables_connection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "Documents"
            source.mkdir()
            file = source / "button-test.txt"
            file.write_text("sync button copied this", encoding="utf-8")
            old = time.time() - 60
            os.utime(file, (old, old))
            target = root / "Shared drives" / "Gloria_Brain" / "Member1"
            target.mkdir(parents=True)
            store = Store(root / "config")
            with store.open() as db:
                db.execute(
                    "INSERT INTO connections(source,target,member,smart,date_mode,exclusions,previewed,enabled) "
                    "VALUES (?,?,?,?,?,?,1,0)",
                    (str(source), str(target), "Member1", 1, "modification", "[]"),
                )
            window = MainWindow(store)
            window.start_button.click()
            self.assertIsNotNone(window.worker)
            self.assertTrue(window.worker.wait(10000))
            self.app.processEvents()
            copied = list(target.rglob("button-test.txt"))
            self.assertEqual(len(copied), 1)
            self.assertEqual(copied[0].read_text(encoding="utf-8"), "sync button copied this")
            self.assertIn("Local copy finished", window.status.text())
            window.pause_button.click()
            self.assertEqual(store.connections()[0]["enabled"], 0)
            self.assertIn("Paused. Background schedule is off", window.status.text())
            window.quit_window()
            window.deleteLater()
            self.app.processEvents()

    def test_v02_buttons_visible_history_page_and_live_feed(self):
        from PySide6.QtWidgets import QPushButton, QToolButton
        working = tempfile.TemporaryDirectory()
        self.addCleanup(working.cleanup)
        store = Store(Path(working.name) / "settings")
        with store.open() as db:
            db.execute("INSERT INTO events(run_id, connection_id, at, source, target, size, status) "
                       "VALUES (1, 1, '2026-12-11T19:00:00+05:30', 'C:/w/spec.pdf', 'G:/x/spec.pdf', 2048, 'copied')")
        window = MainWindow(store)
        self.addCleanup(window.timer.stop)
        labels = {button.text() for button in window.findChildren(QPushButton)}
        for label in ("+ Add Folder", "Start Sync", "Pause", "Sync Now", "Edit", "Remove",
                      "Open Source", "Open Destination", "View History", "Settings"):
            self.assertIn(label, labels)
        self.assertFalse(any("More" in tool.text() for tool in window.findChildren(QToolButton)))
        self.assertEqual(window.feed.count(), 3)  # one row, hidden empty label, stretch
        window.history()
        self.assertEqual(window.pages.currentIndex(), 1)
        self.assertEqual(window.history_files.rowCount(), 1)
        self.assertEqual(window.history_files.item(0, 4).text(), "Copied")
        window.history_filter.setCurrentIndex(window.history_filter.findData("error"))
        self.assertEqual(window.history_files.rowCount(), 0)
        window.show_progress("Local copy 50/100 bytes (50%) · 1/2 files · 50 B of 100 B · 10 B/s · a.pdf")
        self.assertEqual(window.activity.value(), 50)
        self.assertEqual(window.stat_files.text(), "Files · 1 / 2")
        self.assertIn("a.pdf", window.current_file.text())

    def test_v02_destination_found_automatically_for_member(self):
        working = tempfile.TemporaryDirectory()
        self.addCleanup(working.cleanup)
        root = Path(working.name) / "Shared drives" / "Gloria_Brain"
        for member in ("Owner", "Member1", "Member3"):
            (root / member).mkdir(parents=True)
        store = Store(Path(working.name) / "settings")
        window = MainWindow(store)
        self.addCleanup(window.timer.stop)
        with patch("gloria.ui.detect_member_folder", side_effect=lambda member: root / member
                   if (root / member).is_dir() else None):
            dialog = ConnectionDialog(window, None)
            self.assertEqual(Path(dialog.target.text()), root / "Member1")
            dialog.member.setCurrentText("Owner")
            self.assertEqual(Path(dialog.target.text()), root / "Owner")
            dialog.member.setCurrentText("Member3")
            self.assertEqual(Path(dialog.target.text()), root / "Member3")
            self.assertIn("Found automatically", dialog.target_hint.text())
            self.assertEqual(dialog.preview_button.text(), "Preview && Save")
