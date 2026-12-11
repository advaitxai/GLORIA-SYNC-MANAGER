import fnmatch
import hashlib
import json
import logging
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path

from .platform import MAC, WINDOWS, destination_for, job_lock, source_read_lock, system_program

LOG = logging.getLogger("gloria")
DEFAULT_EXCLUSIONS = (
    "*.tmp", "*.temp", "~$*", "*.lnk", "*.url", "*.part", "*.crdownload",
    "*.download", "*.gdrive", "*.exe", "*.msi", "*.dll", "*.scr", "desktop.ini", "thumbs.db",
    "ntuser.*", "appdata", "cache", "caches", "__pycache__", "node_modules",
    "personal", ".env", ".env.*", "*.pem", "*.key", "*.pfx", "*.p12",
    "credentials*.json", "service_account*.json", "service-account*.json", "token*.json",
    "oauth*.json", "client_secret*.json", "secrets*", "id_rsa*", "id_ed25519*",
    "*.p8", "*.ppk", "*.jks", "*.keystore", "*.kdbx",
)
CATEGORIES = {
    "Images": "jpg jpeg png gif bmp heic heif webp tiff tif avif",
    "Videos": "mp4 mov mkv avi webm m4v mpg mpeg",
    "PDFs": "pdf", "Documents": "doc docx docm odt txt rtf md",
    "Excel": "xls xlsx xlsm xlsb csv ods",
    "Presentations": "ppt pptx pptm odp key",
    "Audio": "mp3 wav ogg flac aac m4a",
    "Design Files": "psd psb ai svg eps indd fig sketch dwg dxf blend",
    "Archives": "zip tar gz bz2 xz rar 7z",
    "Code": "py js jsx ts tsx html css json xml yaml yml sql sh ps1 cs java cpp rb go rs bat cmd",
}
EXTENSIONS = {ext: category for category, values in CATEGORIES.items() for ext in values.split()}
MONTHS = ("January February March April May June July August September October November December").split()


class FileBusy(OSError):
    pass


def timestamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def unsafe_entry(path):
    info = path.lstat()
    attrs = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(attrs & (
        stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_SYSTEM | stat.FILE_ATTRIBUTE_HIDDEN
    ))


def overlap(a, b):
    a, b = a.resolve(), b.resolve()
    return a.is_relative_to(b) or b.is_relative_to(a)


def validate(source, target, other_connections=()):
    if not source.is_dir() or not target.is_dir():
        raise OSError("Both folders must be available.")
    if not source.name or overlap(source, target):
        raise ValueError("Choose a source folder and a separate destination outside that source.")
    for other in other_connections:
        other_source = Path(other["source"])
        try:
            other_target = destination_for(other["target"], other["member"])
        except OSError:
            other_target = Path(other["target"])
        if overlap(source, other_target) or overlap(other_source, target):
            raise ValueError("A source and destination overlap across connections.")


def check_writable(target):
    with tempfile.TemporaryDirectory(prefix=".gloria-probe-", dir=target) as directory:
        stage = Path(directory) / "test"
        stage.write_bytes(b"Gloria write check")
        publish(stage, Path(directory) / "renamed")


def candidates(source, exclusions, stats=None):
    patterns = DEFAULT_EXCLUSIONS + tuple(exclusions)
    if stats is None:
        stats = {"eligible": 0, "excluded_files": 0, "excluded_folders": 0}

    def excluded(root, name):
        path = root / name
        relative = path.relative_to(source).as_posix().casefold()
        return name.startswith(".") or any(
            fnmatch.fnmatchcase(name.casefold(), pattern.casefold()) or
            fnmatch.fnmatchcase(relative, pattern.casefold()) for pattern in patterns
        ) or unsafe_entry(path)

    def walk_error(error):
        raise error

    for directory, folders, files in os.walk(source, onerror=walk_error):
        root = Path(directory)
        kept_folders = []
        for name in sorted(folders):
            if excluded(root, name):
                stats["excluded_folders"] += 1
            else:
                kept_folders.append(name)
        folders[:] = kept_folders
        for name in sorted(files):
            path = root / name
            if excluded(root, name) or not path.is_file():
                stats["excluded_files"] += 1
            else:
                stats["eligible"] += 1
                yield path


def digest(path):
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


def fingerprint(info):
    return info.st_size, info.st_mtime_ns, info.st_ctime_ns


def extract_metadata(path):
    if EXTENSIONS.get(path.suffix.lower()[1:]) != "Images":
        return {}
    from PIL import Image
    try:
        with Image.open(path) as image:
            exif = image.getexif()
            original = exif.get_ifd(34665).get(36867) or exif.get(36867)
            return {
                "width": image.width, "height": image.height, "format": image.format,
                "capture_date": str(original) if original else None,
            }
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return {}


def creation_date(info):
    return getattr(info, "st_birthtime", info.st_ctime if WINDOWS else info.st_mtime)


def relative_destination(connection, source, path, info, metadata):
    if not connection["smart"]:
        return path.relative_to(source)
    date = datetime.fromtimestamp(info.st_mtime)
    if connection["date_mode"] == "creation":
        date = datetime.fromtimestamp(creation_date(info))
    elif connection["date_mode"] == "capture":
        try:
            date = datetime.strptime(metadata.get("capture_date") or "", "%Y:%m:%d %H:%M:%S")
        except ValueError:
            pass
    category = EXTENSIONS.get(path.suffix.lower()[1:], "Others")
    month = f"{date.month:02d}-{MONTHS[date.month - 1]}"
    return Path(source.name, category, str(date.year), month, path.name)


def ensure_safe_parent(root, relative):
    parent = root
    for part in relative.parent.parts:
        parent /= part
        parent.mkdir(exist_ok=True)
        if unsafe_entry(parent) or not parent.is_dir():
            raise OSError(f"Unsafe destination directory: {parent}")
    return parent


def publish(staged, target):
    """Move the staged file into place without ever replacing an existing file."""
    if WINDOWS:
        os.rename(staged, target)  # fails with FileExistsError when target exists
    elif MAC:
        # Google Drive's File Provider volume may not support hard links; renamex_np(RENAME_EXCL) is atomic and safe.
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.renamex_np(os.fsencode(staged), os.fsencode(target), 0x00000004) != 0:
            error = ctypes.get_errno()
            if error == 17:
                raise FileExistsError(error, os.strerror(error), str(target))
            raise OSError(error, os.strerror(error), str(target))
    else:
        os.link(staged, target)


def copy_to_stage(path, stage, smart, progress=lambda copied, total: None):
    if smart or MAC:  # macOS has no Robocopy: use the same verified chunked copy
        target = stage / path.name
        total = path.stat().st_size
        copied = 0
        with path.open("rb") as source, target.open("wb") as destination:
            while chunk := source.read(1024 * 1024):
                destination.write(chunk)
                copied += len(chunk)
                progress(copied, total)
            destination.flush()
            os.fsync(destination.fileno())
        shutil.copystat(path, target)
        return
    if not WINDOWS:
        raise OSError("Standard mode requires Windows Robocopy.")
    args = [
        system_program("robocopy.exe"), path.parent, stage, path.name,
        "/COPY:DAT", "/R:1", "/W:2", "/XJ",
    ]
    process = subprocess.Popen(
        args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0,
        creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0,
    )
    total = path.stat().st_size
    tail = ""
    buffer = b""
    deadline = time.monotonic() + 1800
    try:
        while True:
            if time.monotonic() > deadline:
                process.kill()
                raise OSError("Robocopy timed out.")
            chunk = process.stdout.read1(4096) if hasattr(process.stdout, "read1") else process.stdout.read(4096)
            if not chunk:
                break
            buffer += chunk
            tail = (tail + chunk.decode("utf-8", errors="replace"))[-2000:]
            lines = buffer.replace(b"\r", b"\n").split(b"\n")
            buffer = lines.pop()
            for line in lines:
                match = re.search(rb"(\d{1,3})%", line)
                if match:
                    percent = min(100, int(match.group(1)))
                    progress(total * percent // 100, total)
        returncode = process.wait(timeout=max(1, deadline - time.monotonic()))
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        if process.stdout:
            process.stdout.close()
    if returncode >= 8:
        raise OSError(f"Robocopy exit {returncode}: {tail[-1000:]}")
    progress(total, total)


def same_content(path, content_hash):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISREG(info.st_mode) and not unsafe_entry(path) and digest(path) == content_hash


def record(store, connection, path, target, content_hash, info, metadata):
    with store.open() as db:
        db.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
            connection["id"], str(path), content_hash, str(target), info.st_size,
            creation_date(info), info.st_mtime, json.dumps(metadata),
        ))


FULL_VERIFY_SECONDS = 24 * 3600


def unchanged(store, connection, path, info):
    """True when the index shows this exact source version was already published and its copy is still there.

    Reads only metadata, so unchanged files cost no source or Google Drive reads."""
    with store.open() as db:
        row = db.execute(
            "SELECT target, size, modified FROM files WHERE connection_id=? AND source=? ORDER BY rowid DESC LIMIT 1",
            (connection["id"], str(path)),
        ).fetchone()
    if not row or row["size"] != info.st_size or row["modified"] != info.st_mtime:
        return False
    try:
        target = Path(row["target"]).lstat()
    except OSError:
        return False
    return stat.S_ISREG(target.st_mode) and target.st_size == info.st_size


def full_verify_due(store, key):
    try:
        last = float(store.setting(f"verified_{key}", "0"))
    except ValueError:
        last = 0.0
    return time.time() - last >= FULL_VERIFY_SECONDS


def event(store, run_id, connection, path, target, size, status, detail=""):
    with store.open() as db:
        db.execute(
            "INSERT INTO events(run_id, connection_id, at, source, target, size, status, detail) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (run_id, connection["id"], timestamp(), str(path), str(target) if target else None, size, status, detail),
        )
        db.execute("DELETE FROM events WHERE id <= (SELECT max(id) FROM events) - 20000")


def human_bytes(value):
    value = float(value)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def process(store, connection, source, root, path, progress=lambda copied, total: None):
    with source_read_lock(path):
        if unsafe_entry(path) or not path.is_file():
            raise OSError("Source changed to an unsupported file type.")
        return process_locked(store, connection, source, root, path, progress)


def process_locked(store, connection, source, root, path, progress=lambda copied, total: None):
    info = path.stat()
    if time.time() - info.st_mtime < 3:
        raise FileBusy("Recently modified. Will retry.")
    content_hash = digest(path)
    metadata = extract_metadata(path) if connection["smart"] else {}
    if fingerprint(path.stat()) != fingerprint(info):
        raise FileBusy("Changed while reading. Will retry.")
    relative = relative_destination(connection, source, path, info, metadata)
    if connection["smart"]:
        with store.open() as db:
            entries = db.execute(
                "SELECT DISTINCT target FROM files WHERE hash=?",
                (content_hash,),
            ).fetchall()
        for entry in entries:
            indexed = Path(entry["target"])
            if indexed.resolve().is_relative_to(root.resolve()) and same_content(indexed, content_hash):
                record(store, connection, path, indexed, content_hash, info, metadata)
                return False, indexed
    parent = ensure_safe_parent(root, relative)

    def destinations():
        yield parent / path.name
        # Keep the version name within the Windows component length limit.
        stem = path.stem[:100]
        suffix = path.suffix[:30]
        yield parent / f"{stem} ({content_hash[:16]}){suffix}"
        for number in range(2, 10001):
            yield parent / f"{stem} ({content_hash[:16]}-{number}){suffix}"

    with ExitStack() as cleanup:
        staged = None
        for target in destinations():
            if same_content(target, content_hash):
                record(store, connection, path, target, content_hash, info, metadata)
                return False, target
            if os.path.lexists(target):
                continue
            if staged is None:
                temporary = cleanup.enter_context(tempfile.TemporaryDirectory(prefix=".gloria-copy-", dir=parent))
                copy_to_stage(path, Path(temporary), connection["smart"], progress)
                staged = Path(temporary) / path.name
                if fingerprint(path.stat()) != fingerprint(info) or digest(staged) != content_hash:
                    raise FileBusy("Changed during copy. Will retry.")
            try:
                publish(staged, target)
            except FileExistsError:
                continue
            record(store, connection, path, target, content_hash, info, metadata)
            return True, target
    raise OSError("Could not allocate a versioned destination filename.")


def run(store, progress=lambda message: None, only=None):
    with job_lock(store.root) as acquired:
        if not acquired:
            progress("A copy job is already running.")
            return False
        connections = store.connections()
        with store.open() as db:
            db.execute(
                "UPDATE runs SET finished=?, errors=errors+1, detail='Interrupted before completion.' "
                "WHERE finished IS NULL", (timestamp(),),
            )
        for connection in connections:
            key = connection["id"]
            if not (connection["enabled"] and connection["previewed"]) or (only is not None and only != key):
                continue
            with store.open() as db:
                run_id = db.execute(
                    "INSERT INTO runs(connection_id, started) VALUES (?, ?)", (key, timestamp()),
                ).lastrowid
            copied = skipped = errors = 0
            detail = ""
            updated_at = 0
            try:
                root = destination_for(connection["target"], connection["member"])
                source = Path(connection["source"])
                validate(source, root, [row for row in connections if row["id"] != key])
                paths = list(candidates(source, json.loads(connection["exclusions"])))
                verify = full_verify_due(store, key)
                pending = []
                sizes = {}
                for item in paths:
                    try:
                        info = item.stat()
                    except OSError:
                        pending.append(item)
                        sizes[item] = 0
                        continue
                    if not verify and unchanged(store, connection, item, info):
                        skipped += 1
                    else:
                        pending.append(item)
                        sizes[item] = info.st_size
                if pending:
                    check_writable(root)
                eligible = len(pending)
                total_bytes = sum(sizes.values())
                processed_bytes = 0
                started = time.monotonic()

                def label(done, index, name, prefix=""):
                    percent = min(100, int(done * 100 / total_bytes)) if total_bytes else (
                        min(100, int(index * 100 / eligible)) if eligible else 100)
                    elapsed = max(0.001, time.monotonic() - started)
                    speed = done / elapsed
                    left = (total_bytes - done) / speed if speed > 0 and total_bytes else 0
                    eta = f" · {int(left // 60)}m {int(left % 60):02d}s left" if done and left >= 1 else ""
                    text = (f"Local copy {done}/{total_bytes} bytes ({percent}%) · {index}/{eligible} files · "
                            f"{human_bytes(done)} of {human_bytes(total_bytes)} · {human_bytes(speed)}/s{eta} · "
                            f"{prefix}{name}")
                    return percent, text

                percent, detail = label(0, 0, "Checking files" if pending else "Everything is already up to date")
                progress(f"COPYING|{percent}|{detail}")
                for path_index, path in enumerate(pending):
                    with store.open() as db:
                        row = db.execute("SELECT * FROM connections WHERE id=?", (key,)).fetchone()
                    if not row or tuple(row) != tuple(connection):
                        detail = "Connection paused, removed, or changed."
                        break
                    size = sizes[path]

                    def update_bytes(current, file_total):
                        nonlocal updated_at
                        done = min(total_bytes, processed_bytes + min(current, file_total))
                        percent, text = label(done, path_index, path.name)
                        progress(f"COPYING|{percent}|{text}")
                        if time.monotonic() - updated_at > 0.25:
                            with store.open() as db:
                                db.execute("UPDATE runs SET copied=?, skipped=?, errors=?, detail=? WHERE id=?",
                                           (copied, skipped, errors, text, run_id))
                            updated_at = time.monotonic()
                    try:
                        update_bytes(0, size)
                        was_copied, target = process(store, connection, source, root, path, update_bytes)
                        if was_copied:
                            copied += 1
                            event(store, run_id, connection, path, target, size, "copied")
                        else:
                            skipped += 1
                            if not verify:
                                event(store, run_id, connection, path, target, size, "present")
                        processed_bytes += size
                        percent, detail = label(processed_bytes, path_index + 1, path.name)
                        progress(f"COPYING|{percent}|{detail}")
                        with store.open() as db:
                            db.execute("UPDATE runs SET copied=?, skipped=?, errors=?, detail=? WHERE id=?",
                                       (copied, skipped, errors, detail, run_id))
                        updated_at = time.monotonic()
                    except (OSError, ValueError, RuntimeError) as error:
                        errors += 1
                        LOG.warning("%s: %s", path, error)
                        event(store, run_id, connection, path, None, size, "error", str(error))
                        percent, detail = label(processed_bytes, path_index, f"{path.name} · {error}", "error: ")
                        progress(f"COPYING|{percent}|{detail}")
                if verify and not errors and detail != "Connection paused, removed, or changed.":
                    store.set(f"verified_{key}", time.time())
            except (OSError, ValueError, RuntimeError) as error:
                errors += 1
                detail = str(error)
                LOG.warning("Connection %s: %s", key, error)
            finally:
                with store.open() as db:
                    db.execute(
                        "UPDATE runs SET finished=?, copied=?, skipped=?, errors=?, detail=? WHERE id=?",
                        (timestamp(), copied, skipped, errors, detail, run_id),
                    )
        return True
