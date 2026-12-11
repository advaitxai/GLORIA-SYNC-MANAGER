import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from gloria import engine
from gloria.platform import WINDOWS, destination_for, job_lock
from gloria.store import Store


class EngineTests(unittest.TestCase):
    def setUp(self):
        working = tempfile.TemporaryDirectory()
        self.addCleanup(working.cleanup)
        self.root = Path(working.name)
        self.source = self.root / "Desktop"
        self.source.mkdir()
        self.target = self.root / "Gloria_Brain" / "Member2"
        self.target.mkdir(parents=True)
        self.store = Store(self.root / "settings")
        self.stamp = datetime(2026, 12, 4, 11).timestamp()
        self.connect(self.source, self.target)

    def connect(self, source, target, smart=1, mode="modification", exclusions=()):
        with self.store.open() as db:
            return db.execute(
                "INSERT INTO connections(source,target,member,smart,date_mode,exclusions,enabled,previewed) "
                "VALUES (?,?,?,?,?,?,1,1)", (str(source), str(target), "Member2", smart, mode, json.dumps(exclusions)),
            ).lastrowid

    def write(self, name, body):
        path = self.source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        os.utime(path, (self.stamp, self.stamp))
        return path

    def latest(self):
        with self.store.open() as db:
            row = db.execute("SELECT copied,skipped,errors FROM runs ORDER BY id DESC").fetchone()
            return tuple(row) if row else None

    def test_smart_sort_and_index(self):
        source = self.write("spec.pdf", b"sample spec")
        engine.run(self.store)
        output = self.target / "Desktop/PDFs/2026/12-December/spec.pdf"
        self.assertEqual(output.read_bytes(), source.read_bytes())
        self.assertEqual(output.stat().st_mtime, source.stat().st_mtime)
        with self.store.open() as db:
            record = db.execute("SELECT * FROM files").fetchone()
            self.assertEqual(record["hash"], engine.digest(source))
            self.assertEqual(record["source"], str(source))
        self.assertEqual(self.latest(), (1, 0, 0))

    def test_duplicate_and_modified_collision(self):
        source = self.write("a.txt", b"v1")
        self.write("b.txt", b"v1")
        engine.run(self.store)
        self.assertEqual(self.latest(), (1, 1, 0))
        self.write("a.txt", b"v2")
        later = self.stamp + 60
        os.utime(source, (later, later))
        engine.run(self.store)
        self.assertEqual(self.latest(), (1, 1, 0))
        self.assertEqual(source.read_bytes(), b"v2")
        self.assertEqual(
            {file.read_bytes() for file in self.target.rglob("*.txt")}, {b"v1", b"v2"},
        )
        engine.run(self.store)
        self.assertEqual(self.latest(), (0, 2, 0))

    def test_capture_date_and_fallback(self):
        with self.store.open() as db:
            db.execute("UPDATE connections SET date_mode='capture'")
        photo = self.source / "photo.jpg"
        exif = Image.Exif()
        exif[36867] = "2020:03:05 07:08:09"
        Image.new("RGB", (8, 8)).save(photo, exif=exif)
        os.utime(photo, (self.stamp, self.stamp))
        self.write("note.txt", b"demo")
        engine.run(self.store)
        self.assertTrue((self.target / "Desktop/Images/2020/03-March/photo.jpg").exists())
        self.assertTrue((self.target / "Desktop/Documents/2026/12-December/note.txt").exists())

    def test_filter_and_pause(self):
        self.write("junk.exe", b"junk")
        self.write("cache/file.txt", b"cache")
        self.write("sub/.env", b"credential")
        self.write("private/house.txt", b"private")
        self.write("work.txt", b"work")
        with self.store.open() as db:
            db.execute("UPDATE connections SET exclusions=?", (json.dumps(["private"]),))
        engine.run(self.store)
        self.assertEqual(self.latest(), (1, 0, 0))
        with self.store.open() as db:
            db.execute("UPDATE connections SET enabled=0")
        self.write("next.txt", b"next")
        engine.run(self.store)
        self.assertFalse(list(self.target.rglob("next.txt")))

    def test_preview_counts_eligible_and_excluded_files(self):
        self.write("work.pdf", b"work")
        self.write("cache/hidden.txt", b"filtered")
        self.write("installer.exe", b"filtered")
        self.write("service_account.json", b"credential")
        self.write("token.json", b"credential")
        stats = {"eligible": 0, "excluded_files": 0, "excluded_folders": 0}
        found = list(engine.candidates(self.source, (), stats))
        self.assertEqual([path.name for path in found], ["work.pdf"])
        self.assertEqual(stats, {"eligible": 1, "excluded_files": 3, "excluded_folders": 1})

    def test_multiple_connections(self):
        self.write("one.txt", b"one")
        projects = self.root / "Projects"
        projects.mkdir()
        self.connect(projects, self.target)
        other = projects / "two.txt"
        other.write_bytes(b"two")
        os.utime(other, (self.stamp, self.stamp))
        engine.run(self.store)
        self.assertTrue(list(self.target.rglob("one.txt")))
        self.assertTrue(list(self.target.rglob("two.txt")))

    def test_unchanged_files_are_not_read_again(self):
        for index in range(5):
            self.write(f"f{index}.pdf", os.urandom(4096))
        engine.run(self.store)
        self.assertEqual(self.latest(), (5, 0, 0))
        reads = []
        original = engine.digest
        with patch("gloria.engine.digest", side_effect=lambda path: reads.append(path) or original(path)), \
                patch("gloria.engine.check_writable", side_effect=AssertionError("probe must not run")):
            engine.run(self.store)
        self.assertEqual(self.latest(), (0, 5, 0))
        self.assertEqual(reads, [])

    def test_same_size_same_time_rewrite_found_by_daily_verify(self):
        source = self.write("a.txt", b"v1")
        engine.run(self.store)
        self.write("a.txt", b"v2")
        engine.run(self.store)
        self.assertEqual(self.latest(), (0, 1, 0))
        self.store.set("verified_1", 0)
        engine.run(self.store)
        self.assertEqual(self.latest(), (1, 0, 0))
        self.assertEqual({file.read_bytes() for file in self.target.rglob("a*.txt")}, {b"v1", b"v2"})
        self.assertEqual(source.read_bytes(), b"v2")

    def test_events_record_each_copied_file(self):
        self.write("one.pdf", b"one")
        self.write("two.pdf", b"two")
        engine.run(self.store)
        with self.store.open() as db:
            rows = db.execute("SELECT status, size FROM events ORDER BY id").fetchall()
        self.assertEqual([tuple(row) for row in rows], [("copied", 3), ("copied", 3)])

    def test_missing_destination_recovery(self):
        self.write("recover.txt", b"recover")
        self.target.rmdir()
        with patch("gloria.platform.shared_drives", return_value=[]):
            engine.run(self.store)
        self.assertEqual(self.latest(), (0, 0, 1))
        self.target.mkdir()
        engine.run(self.store)
        self.assertEqual(self.latest(), (1, 0, 0))

    def test_permission_failure_keeps_source(self):
        source = self.write("keep.txt", b"keep")
        with patch("gloria.engine.check_writable", side_effect=PermissionError("Access denied")):
            engine.run(self.store)
        self.assertEqual(self.latest(), (0, 0, 1))
        self.assertEqual(source.read_bytes(), b"keep")

    def test_recursive_connections_rejected(self):
        target = self.source / "Gloria_Brain" / "Member2"
        target.mkdir(parents=True)
        with self.assertRaises(ValueError):
            engine.validate(self.source, target)
        with self.assertRaises(ValueError):
            destination_for(self.target, "Member1")

    def test_nested_source_connections_deduplicate_identical_file(self):
        nested = self.source / "advait-ai-os-starter"
        nested.mkdir()
        (nested / "repeat.txt").write_bytes(b"same local source")
        os.utime(nested / "repeat.txt", (self.stamp, self.stamp))
        self.connect(nested, self.target)
        engine.run(self.store)
        self.assertEqual(len(list(self.target.rglob("repeat.txt"))), 1)
        with self.store.open() as db:
            indexed = db.execute("SELECT count(*) FROM files WHERE source LIKE '%repeat.txt'").fetchone()[0]
        self.assertEqual(indexed, 2)

    def test_progress_reports_file_count_and_percent(self):
        self.write("one.txt", b"one")
        self.write("two.txt", b"two")
        updates = []
        engine.run(self.store, updates.append)
        progress = [message for message in updates if message.startswith("COPYING|")]
        self.assertTrue(any(message.startswith("COPYING|50|") for message in progress))
        self.assertTrue(any(message.startswith("COPYING|100|") for message in progress))

    def test_progress_reports_bytes_while_large_file_is_copying(self):
        source = self.source / "large.bin"
        source.write_bytes(b"x" * (3 * 1024 * 1024))
        os.utime(source, (self.stamp, self.stamp))
        updates = []
        engine.run(self.store, updates.append)
        percentages = [int(message.split("|", 2)[1]) for message in updates
                       if message.startswith("COPYING|")]
        self.assertIn(33, percentages)
        self.assertIn(66, percentages)
        self.assertEqual(percentages[-1], 100)

    def test_relocation_requires_unique_member_folder(self):
        moved = self.root / "new_drive" / "Shared drives" / "Gloria_Brain"
        (moved / "Member2").mkdir(parents=True)
        self.target.rmdir()
        with patch("gloria.platform.shared_drives", return_value=[moved]):
            self.assertEqual(destination_for(self.target, "Member2"), moved / "Member2")
        with patch("gloria.platform.shared_drives", return_value=[moved, moved]):
            with self.assertRaises(OSError):
                destination_for(self.target, "Member2")

    def test_copy_interruption_retries_without_partial_output(self):
        source = self.write("important.txt", b"original")
        def fail(path, stage, smart, progress):
            (stage / path.name).write_bytes(b"partial")
            raise OSError("simulated disconnect")
        with patch("gloria.engine.copy_to_stage", side_effect=fail):
            engine.run(self.store)
        self.assertFalse(list(self.target.rglob("*.txt")))
        self.assertEqual(source.read_bytes(), b"original")
        with self.store.open() as db:
            db.execute("INSERT INTO runs(connection_id,started) VALUES (1,?)", (engine.timestamp(),))
        engine.run(self.store)
        self.assertEqual(self.latest(), (1, 0, 0))
        with self.store.open() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM runs WHERE finished IS NULL").fetchone()[0], 0)

    def test_large_file_streaming(self):
        source = self.source / "large.bin"
        with source.open("wb") as data:
            for _ in range(64):
                data.write(b"x" * 1024 * 1024)
        os.utime(source, (self.stamp, self.stamp))
        engine.run(self.store)
        output = next(self.target.rglob("large.bin"))
        self.assertEqual(engine.digest(output), engine.digest(source))

    def test_overlap_guard(self):
        with job_lock(self.store.root) as acquired:
            self.assertTrue(acquired)
            self.assertFalse(engine.run(self.store))
        self.assertIsNone(self.latest())

    def test_standard_layout_and_source_deletions(self):
        with self.store.open() as db:
            db.execute("UPDATE connections SET smart=0")
        source = self.write("nested/spec.pdf", b"standard")
        if WINDOWS:
            engine.run(self.store)
        else:
            # Keep native Robocopy on Windows. Substitute its staged copy on Linux.
            with patch("gloria.engine.copy_to_stage",
                       side_effect=lambda path, stage, smart, progress:
                       shutil.copy2(path, stage / path.name)):
                engine.run(self.store)
        output = self.target / "nested/spec.pdf"
        self.assertEqual(output.read_bytes(), source.read_bytes())
        source.unlink()
        engine.run(self.store)
        self.assertTrue(output.exists())

    def test_unstable_source_is_retried(self):
        source = self.write("locked.pdf", b"data")
        with patch("gloria.engine.source_read_lock", side_effect=PermissionError("writer lock")):
            engine.run(self.store)
        self.assertEqual(self.latest(), (0, 0, 1))
        self.assertTrue(source.is_file())
        engine.run(self.store)
        self.assertEqual(self.latest(), (1, 0, 0))

    def test_preview_required(self):
        self.write("pending.txt", b"pending")
        with self.store.open() as db:
            db.execute("UPDATE connections SET previewed=0")
        engine.run(self.store)
        self.assertIsNone(self.latest())


if __name__ == "__main__":
    unittest.main()
